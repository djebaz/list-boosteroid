import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))

from catalogue_model import SHARED_FIELDS
from generate_catalogue_html import build
from xbox_metadata import normalize, project, select_cover, select_rows, verified_bindings

ID = "9ABCDEFGHIJK"


class XboxMetadataPilotTest(unittest.TestCase):
    def row(self):
        return dict(boosteroid_id="42", title="Example (Xbox)", game_group_id="",
                    steam_member=False, launch_platforms="Xbox", cover_image="",
                    short_description="", long_description="", developer="Existing studio",
                    publisher="", steam_genres="", content_warnings="", age_rating="")

    def test_selects_landscape_using_only_safe_image_urls(self):
        def art(url, purpose="TitledHeroArt"):
            return dict(Uri=url, ImagePurpose=purpose, Width=1920, Height=1080)
        good = "https://store-images.s-microsoft.com/image/example"
        self.assertEqual(select_cover([art(good + "?sig=private"), art(good, "Screenshot"),
                                       art(good.replace("https:", ""), "SuperHeroArt")]), good)

    def test_normalizes_explicit_fields_and_preserves_existing_data(self):
        product = dict(ProductId=ID, ProductType="Game", ProductKind="Game",
                       LocalizedProperties=[dict(Language="en-us", ProductTitle="Example",
                                                 DeveloperName="Microsoft listing studio",
                                                 ShortDescription="<strong>Example</strong>")],
                       Properties={"Categories": ["Racing", "Action & adventure"]},
                       MarketProperties=[dict(Markets=["FR"], OriginalReleaseDate="9998-12-30",
                                              ContentRatings=[dict(RatingSystem="PEGI", RatingId="PEGI:12",
                                                                   RatingDescriptors=["PEGI:Vio", "PEGI:StrVio",
                                                                                      "PEGI:Unknown"])])])
        data = normalize(product)
        self.assertEqual(data["fields"]["short_description"], "Example")
        self.assertEqual(data["fields"]["age_rating"], "PEGI 12")
        self.assertEqual(data["fields"]["genres"], ["Racing"])
        self.assertEqual(data["fields"]["warnings"], ["Extreme violence", "Violence"])
        self.assertNotIn("release_date", data["fields"])
        self.assertEqual(data["audit"]["unmapped_warnings"], ["PEGI:Unknown"])
        self.assertEqual(data["audit"]["pegi_descriptor_codes"], ["PEGI:StrVio", "PEGI:Unknown", "PEGI:Vio"])
        row = self.row()
        self.assertEqual(select_rows([row], 20), [row])
        entry = dict(store_id=ID, title_key="example", history=[[1]], game_pass=False)
        bindings = verified_bindings([row], {"entries": {"42": entry}})
        _, report = project([row], bindings, {ID: data})
        self.assertEqual(report["coverage"]["developer"], {"before": 1, "gained": 0, "still_missing": 0})
        self.assertEqual(project([dict(row, title="Example II (Xbox)")], bindings, {ID: data})[0], {})

    def test_matched_cohort_keeps_steam_baseline_and_rejects_wrong_edition(self):
        xbox = {**dict.fromkeys(SHARED_FIELDS, ""), **self.row(), "game_group_id": "group",
                "store_url": "", "steam_appid": "", "api_status": ""}
        steam = dict(xbox, boosteroid_id="9", steam_member=True, short_description="Steam description",
                     content_type="game", api_status="ok", steam_appid="10",
                     store_url="https://store.steampowered.com/app/10/")
        self.assertEqual(select_rows([xbox, steam], 20), [])
        self.assertEqual(select_rows([xbox, steam], 20, matched=True), [xbox])
        bindings = {"42": ID}
        cached = {"store_id": ID, "titles": ["Example"], "fields": {"short_description": "Xbox description"}}
        _, report = project([xbox], bindings, {ID: cached}, steam_rows=[steam])
        self.assertEqual(report["coverage"]["short_description"], {"before": 1, "gained": 0, "still_missing": 0})
        overlay, report = project([xbox], bindings, {ID: dict(cached, titles=["Example II"])}, steam_rows=[steam])
        self.assertEqual(overlay, {})
        self.assertEqual(report["statuses"], {"identity_unconfirmed": 1})

    def test_overlay_cannot_be_embedded_in_a_production_build(self):
        with self.assertRaisesRegex(ValueError, "private-preview only"):
            build([], xbox_metadata={"42": {}})
