#!/usr/bin/env python3
"""Tests del generador de feed, capítulos, VTT y sitio de Flash Tech."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))

import actualizar_feed as af  # noqa: E402
import episode_meta as em  # noqa: E402
import site_html as sh  # noqa: E402


NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "atom": "http://www.w3.org/2005/Atom",
    "podcast": "https://podcastindex.org/namespace/1.0",
}


class NormalizeSeccionTests(unittest.TestCase):
    def test_efemeride_sin_tilde_y_urls_array(self):
        sec = em.normalize_seccion(
            {
                "inicio": 10,
                "tipo": "efemeride",
                "titular": "Ada Lovelace",
                "urls": [{"label": "Wikipedia", "url": "https://es.wikipedia.org/wiki/Ada_Lovelace"}],
                "cifra": "210 años",
            }
        )
        self.assertEqual(sec["tipo"], "efemeride")
        self.assertEqual(sec["tipo_label"], "Efeméride")
        self.assertEqual(sec["urls"][0]["url"], "https://es.wikipedia.org/wiki/Ada_Lovelace")

    def test_efemeride_con_tilde_legacy(self):
        sec = em.normalize_seccion({"inicio": 1, "tipo": "efeméride", "titular": "X"})
        self.assertEqual(sec["tipo"], "efemeride")
        self.assertEqual(sec["tipo_label"], "Efeméride")

    def test_urls_string_fallback(self):
        sec = em.normalize_seccion(
            {"inicio": 0, "tipo": "noticia", "titular": "X", "urls": "https://example.com/a"}
        )
        self.assertEqual(sec["urls"][0]["url"], "https://example.com/a")


class ChaptersAndVttTests(unittest.TestCase):
    def test_chapters_payload_format(self):
        secs = [
            em.normalize_seccion({"inicio": 6.7, "tipo": "apertura", "titular": "Apertura"}),
            em.normalize_seccion({"inicio": 40.1, "tipo": "noticia", "titular": "GPT", "urls": [
                {"label": "OpenAI", "url": "https://openai.com/x"}
            ]}),
        ]
        payload = em.chapters_payload(secs)
        self.assertEqual(payload["version"], "1.2.0")
        self.assertEqual(payload["chapters"][0]["startTime"], 6.7)
        self.assertEqual(payload["chapters"][1]["title"], "GPT")
        self.assertEqual(payload["chapters"][1]["url"], "https://openai.com/x")

    def test_vtt_with_secciones(self):
        secs = [
            {"inicio": 0.0, "tipo": "apertura", "titular": "A", "tipo_label": "Apertura", "fuente": "", "urls": []},
            {"inicio": 10.0, "tipo": "noticia", "titular": "B", "tipo_label": "Noticia", "fuente": "", "urls": []},
        ]
        vtt = em.build_vtt(secs, ["Hola mundo.", "Segunda parte."], 20.0)
        self.assertIsNotNone(vtt)
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertIn("00:00:00.000 --> 00:00:10.000", vtt)
        self.assertIn("Hola mundo.", vtt)

    def test_vtt_without_secciones_degraded(self):
        vtt = em.build_vtt([], ["Solo guion."], 30.0)
        self.assertIsNotNone(vtt)
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertIn("Solo guion.", vtt)


class FeedIntegrationTests(unittest.TestCase):
    """Usa los datos reales del repo con enrich mockeable si hace falta."""

    @classmethod
    def setUpClass(cls):
        cls.data = af.load_episodios()
        if not cls.data["episodios"]:
            raise unittest.SkipTest("episodios.json vacío")

    def test_guids_and_mp3_urls_stable(self):
        for ep in self.data["episodios"]:
            e = af.enrich(ep)
            self.assertEqual(e["guid"], f"tag:flashtech.victorsnz.dev,{ep.get('slug') or ep['fecha']}:episodio")
            self.assertEqual(e["url"], f"{af.BASE_URL}/audio/{ep['archivo']}")
            self.assertTrue(e["url"].startswith(f"{af.BASE_URL}/audio/"))
            self.assertNotIn("elena", e["url"].lower())

    def test_real_secciones_episodes_have_chapters_files_after_build(self):
        # Genera en un tmp aislado parchando rutas de salida
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            site = tmp_path / "public"
            site.mkdir()
            (site / "audio").mkdir()
            # copiar un mp3 mínimo: reusar uno real via symlink
            sample = next((REPO / "public" / "audio").glob("*.mp3"))
            for ep in self.data["episodios"]:
                dest = site / "audio" / ep["archivo"]
                if not dest.exists():
                    dest.symlink_to(REPO / "public" / "audio" / ep["archivo"])

            patches = {
                "SITE_DIR": site,
                "AUDIO_DIR": site / "audio",
                "COVER_FILE": site / "cover.jpg",
                "FEED_FILE": site / "feed.xml",
                "INDEX_FILE": site / "index.html",
                "CHAPTERS_DIR": site / "chapters",
                "TRANSCRIPTS_DIR": site / "transcripts",
                "EPISODIOS_SITE_DIR": site / "episodios",
                "COMO_SE_HACE_DIR": site / "como-se-hace",
            }
            shutil.copy2(REPO / "public" / "cover.jpg", site / "cover.jpg")
            assets = site / "assets"
            assets.mkdir()
            for name in (
                "logo.png",
                "ada_hero_pose.webp",
                "ada_hero_pose.png",
                "ada_hero_navidad.webp",
                "ada_hero_navidad.png",
                "luces_d.svg",
                "luces_m.svg",
                "site.css",
                "site.js",
            ):
                src = REPO / "public" / "assets" / name
                if src.exists():
                    shutil.copy2(src, assets / name)

            with mock.patch.multiple(af, **patches):
                af.write_outputs(self.data)
                feed = ET.fromstring((site / "feed.xml").read_text(encoding="utf-8"))
                channel = feed.find("channel")
                self.assertIsNotNone(channel)
                self.assertIn("podcastindex.org/namespace/1.0", (site / "feed.xml").read_text(encoding="utf-8"))

                items = {item.find("guid").text: item for item in channel.findall("item")}
                for fecha in ("2026-12-11", "2026-12-12"):
                    guid = f"tag:flashtech.victorsnz.dev,{fecha}:episodio"
                    self.assertIn(guid, items)
                    item = items[guid]
                    ch = item.find("podcast:chapters", NS)
                    self.assertIsNotNone(ch, f"faltan chapters en {fecha}")
                    self.assertEqual(ch.get("type"), "application/json+chapters")
                    self.assertTrue((site / "chapters" / f"{fecha}.json").is_file())
                    payload = json.loads((site / "chapters" / f"{fecha}.json").read_text(encoding="utf-8"))
                    self.assertEqual(payload["version"], "1.2.0")
                    self.assertGreaterEqual(len(payload["chapters"]), 2)

                    tr = item.find("podcast:transcript", NS)
                    self.assertIsNotNone(tr)
                    self.assertEqual(tr.get("type"), "text/vtt")
                    self.assertEqual(tr.get("language"), "es")
                    vtt = (site / "transcripts" / f"{fecha}.vtt").read_text(encoding="utf-8")
                    self.assertTrue(vtt.startswith("WEBVTT"))

                # Chapters solo donde hay secciones.json; sin secciones pero con
                # guion: VTT degradado y sin chapters (se decide por los datos reales).
                for ep in self.data["episodios"]:
                    fecha = ep.get("slug") or ep["fecha"]
                    item = items[f"tag:flashtech.victorsnz.dev,{fecha}:episodio"]
                    tiene_secciones = (REPO / "data" / "episodios" / fecha / "secciones.json").is_file()
                    if tiene_secciones:
                        self.assertIsNotNone(item.find("podcast:chapters", NS), f"faltan chapters en {fecha}")
                        self.assertTrue((site / "chapters" / f"{fecha}.json").is_file())
                    else:
                        self.assertIsNone(item.find("podcast:chapters", NS), f"chapters inesperados en {fecha}")
                        if em.load_guion_paragraphs(fecha):
                            self.assertIsNotNone(item.find("podcast:transcript", NS))
                            self.assertTrue((site / "transcripts" / f"{fecha}.vtt").is_file())

                # HTML generado
                index = (site / "index.html").read_text(encoding="utf-8")
                self.assertIn("ada_hero_pose.webp", index)
                self.assertIn("assets/logo.png", index)
                self.assertIn('id="suscribirse"', index)
                self.assertNotIn("Spotify", index)  # URL pendiente
                self.assertNotIn("Apple Podcasts", index)
                self.assertIn("Linus", index)
                self.assertIn('href="/como-se-hace/"', index)
                self.assertNotIn("index.html#como-se-hace", index)
                self.assertNotIn('href="index.html"', index)
                self.assertIn('href="/"', index)
                # Tema navideño: markup presente, Ada navideña solo en data-* (no en src fijo)
                self.assertIn("isNavidadSeason", index)
                self.assertIn("theme-navidad", index)
                self.assertIn("Felices fiestas desde Flash Tech", index)
                self.assertIn("Edición fiestas", index)
                self.assertIn("nav-luces", index)
                self.assertIn('data-navidad-srcset="assets/ada_hero_navidad.webp"', index)
                self.assertIn('data-navidad-src="assets/ada_hero_navidad.png"', index)
                # Ada navideña solo en data-*; el src/srcset estáticos siguen en pose
                self.assertIn('src="assets/ada_hero_pose.png"', index)
                self.assertIn('srcset="assets/ada_hero_pose.webp"', index)
                self.assertNotRegex(index, r'\ssrc="assets/ada_hero_navidad\.(png|webp)"')
                self.assertNotRegex(index, r'\ssrcset="assets/ada_hero_navidad\.(png|webp)"')

                page = site / "episodios" / "2026-12-12" / "index.html"
                self.assertTrue(page.is_file())
                html = page.read_text(encoding="utf-8")
                self.assertIn("En este episodio", html)
                self.assertIn("Transcripción", html)
                self.assertIn("Fuentes", html)
                self.assertIn("nav-star", html)
                self.assertIn("Linus", html)
                self.assertIn('href="/como-se-hace/"', html)
                self.assertNotIn("index.html#como-se-hace", html)
                self.assertNotIn('href="../../index.html"', html)

                como = site / "como-se-hace" / "index.html"
                self.assertTrue(como.is_file())
                como_html = como.read_text(encoding="utf-8")
                self.assertIn('id="suscribirse"', como_html)
                self.assertIn('aria-current="page"', como_html)
                self.assertIn('href="/como-se-hace/"', como_html)
                for name in ("Victor Sanchez", "Ada", "Andy", "Walt", "Linus"):
                    self.assertIn(name, como_html)
                self.assertNotIn("index.html#como-se-hace", como_html)
                self.assertNotIn('href="index.html"', como_html)
                self.assertNotIn('href="../index.html"', como_html)

                archive = site / "episodios" / "index.html"
                if archive.is_file():
                    arch_html = archive.read_text(encoding="utf-8")
                    self.assertNotIn("index.html#como-se-hace", arch_html)
                    self.assertNotIn('href="../index.html"', arch_html)
                    self.assertIn('href="/como-se-hace/"', arch_html)

                # GUIDs y enclosures intactos respecto al JSON
                for ep in self.data["episodios"]:
                    guid = f"tag:flashtech.victorsnz.dev,{ep.get('slug') or ep['fecha']}:episodio"
                    enc = items[guid].find("enclosure")
                    self.assertEqual(enc.get("url"), f"{af.BASE_URL}/audio/{ep['archivo']}")


class FuentesParseTests(unittest.TestCase):
    def test_parse_fuentes_12(self):
        fuentes = em.parse_fuentes_md("2026-12-12")
        self.assertGreaterEqual(len(fuentes), 8)
        urls = {f["url"] for f in fuentes}
        self.assertTrue(any("openai.com" in u for u in urls))


class NavidadSeasonTests(unittest.TestCase):
    """Espejo en Python de isNavidadSeason() del script inline (sin runner JS)."""

    def test_boundaries(self):
        cases = [
            (12, 7, False),
            (12, 8, True),
            (12, 31, True),
            (1, 1, True),
            (1, 8, True),
            (1, 9, False),
            (6, 15, False),
        ]
        for month, day, expected in cases:
            with self.subTest(month=month, day=day):
                self.assertEqual(sh.is_navidad_season(month, day), expected)


if __name__ == "__main__":
    unittest.main()
