#!/usr/bin/env python3
"""Tests del feed aparte de episodios especiales (especiales.xml, /especiales/)."""
from __future__ import annotations

import json
import sys
import unittest
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import especiales as esp  # noqa: E402

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "atom": "http://www.w3.org/2005/Atom",
    "podcast": "https://podcastindex.org/namespace/1.0",
}
BASE = "https://flashtech.victorsnz.dev"


class EspecialesFeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xml = (REPO / "public" / "especiales.xml").read_text(encoding="utf-8")
        cls.channel = ET.fromstring(cls.xml).find("channel")

    def test_canal_especiales(self):
        self.assertEqual(self.channel.findtext("title"), "Flash Tech Especiales")
        self.assertEqual(self.channel.find("itunes:image", NS).get("href"), f"{BASE}/cover.jpg")
        self.assertEqual(self.channel.find("itunes:owner/itunes:email", NS).text, "victor_sanchez@outlook.com")
        self.assertEqual((self.channel.findtext("itunes:block", namespaces=NS) or "").strip(), "Yes")
        self.assertIn("podcastindex.org/namespace/1.0", self.xml)
        self_link = self.channel.find("atom:link", NS)
        self.assertEqual(self_link.get("href"), f"{BASE}/especiales.xml")

    def test_especial_gta6(self):
        items = self.channel.findall("item")
        by_guid = {i.findtext("guid"): i for i in items}
        guid = "tag:flashtech.victorsnz.dev,2026-11-20:especial"
        self.assertIn(guid, by_guid)
        item = by_guid[guid]
        self.assertEqual(item.find("guid").get("isPermaLink"), "false")
        pd = parsedate_to_datetime(item.findtext("pubDate"))
        self.assertEqual(pd.strftime("%Y-%m-%d"), "2026-11-20")
        self.assertEqual(item.findtext("pubDate").strip()[-5:], "-0300")
        self.assertEqual(item.find("enclosure").get("url"), f"{BASE}/audio/especial-2026-11-20.mp3")
        self.assertEqual(item.findtext("link"), f"{BASE}/especiales/2026-11-20/")
        self.assertEqual(
            item.find("podcast:chapters", NS).get("url"), f"{BASE}/especiales/chapters/2026-11-20.json"
        )
        self.assertEqual(
            item.find("podcast:transcript", NS).get("url"), f"{BASE}/especiales/transcripts/2026-11-20.vtt"
        )

    def test_capitulos_y_vtt_alineados(self):
        secs = esp.load_secciones("2026-11-20")
        self.assertEqual(len(secs), 11)
        chapters = json.loads((REPO / "public/especiales/chapters/2026-11-20.json").read_text(encoding="utf-8"))
        self.assertEqual(chapters["version"], "1.2.0")
        self.assertEqual(len(chapters["chapters"]), len(secs))
        vtt = (REPO / "public/especiales/transcripts/2026-11-20.vtt").read_text(encoding="utf-8")
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertEqual(vtt.count(" --> "), len(secs))
        self.assertNotIn("PAUSA", vtt)
        starts = [l.split(" --> ")[0] for l in vtt.splitlines() if " --> " in l]
        self.assertEqual(starts[0], "00:00:21.900")

    def test_urls_de_secciones_salen_de_fuentes(self):
        fuentes = (REPO / "data/especiales/2026-11-20/fuentes.md").read_text(encoding="utf-8")
        for sec in esp.load_secciones("2026-11-20"):
            for u in sec["urls"]:
                self.assertIn(u["url"], fuentes, u["url"])

    def test_feed_principal_no_cambia_ni_incluye_especial(self):
        main = (REPO / "public" / "feed.xml").read_text(encoding="utf-8")
        # El feed principal crece con cada episodio diario: un item por episodio de data/episodios.json.
        episodios = json.loads((REPO / "data" / "episodios.json").read_text(encoding="utf-8"))
        episodios = episodios["episodios"] if isinstance(episodios, dict) else episodios
        self.assertEqual(main.count("<item>"), len(episodios))
        self.assertNotIn(":especial", main)
        self.assertNotIn(":especial<", main)
        self.assertNotIn("especial-2026-11-20", main)
        self.assertNotIn("/especiales/", main)
        self.assertNotIn("2026-11-20", main)

    def test_paginas_y_home(self):
        page = (REPO / "public/especiales/2026-11-20/index.html").read_text(encoding="utf-8")
        for needle in ("data-player", "En este episodio", "Fuentes", "../../audio/especial-2026-11-20.mp3",
                       "assets/especiales/2026-11-20.jpg"):
            self.assertIn(needle, page)
        self.assertTrue((REPO / "public/especiales/index.html").is_file())
        home = (REPO / "public/index.html").read_text(encoding="utf-8")
        self.assertEqual(home.count(esp.HOME_START), 1)
        self.assertIn('href="especiales/2026-11-20/"', home)
        self.assertIn('href="especiales.xml"', home)

    def test_inyeccion_home_es_idempotente(self):
        especiales = esp.load_especiales()["especiales"]
        before = (REPO / "public/index.html").read_text(encoding="utf-8")
        block = esp.render_home_especiales(especiales)
        self.assertEqual(before.count(block), 1)
        # quitar y volver a insertar reproduce el mismo HTML
        stripped = before.replace(block, "", 1)
        marker = '<div class="wrap body">'
        rebuilt = stripped.replace(marker, block + marker, 1)
        self.assertEqual(rebuilt, before)

    def test_guion_descarta_marcas_de_pausa(self):
        paras = esp.load_guion_paragraphs("2026-11-20")
        self.assertEqual(len(paras), 11)
        self.assertNotIn("PAUSA", paras[0])
        self.assertTrue(paras[0].startswith("Esta no te la esperabas"))

    def test_validacion_especiales_ok(self):
        self.assertEqual(esp.validate_especiales(), 0)


if __name__ == "__main__":
    unittest.main()
