"""Shared pytest fixtures generating 100% synthetic public-domain test EPUB and PDF books."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from ebooklib import epub


@pytest.fixture()
def sample_epub(tmp_path: Path) -> Path:
    """Create a valid multi-chapter EPUB with metadata for testing."""
    book = epub.EpubBook()
    book.set_identifier("pagecast-test-epub-001")
    book.set_title("The Starlight Compass")
    book.set_language("en")
    book.add_author("Ada Public")

    c1 = epub.EpubHtml(title="Chapter 1: Departure", file_name="chap_01.xhtml", lang="en")
    c1.content = (
        "<html><body><h1>Chapter 1: Departure</h1>"
        "<p>The harbor was quiet at dawn when Clara checked her brass compass. "
        "A pale mist rose above the wooden piers, carrying the scent of salt and cedar. "
        "She packed two notebooks, a lantern, and an extra coat before boarding the schooner.</p>"
        "<p>Far to the north, a faint beacon flickered against the horizon, promising a long voyage.</p>"
        "</body></html>"
    )

    c2 = epub.EpubHtml(title="Chapter 2: Open Water", file_name="chap_02.xhtml", lang="en")
    c2.content = (
        "<html><body><h1>Chapter 2: Open Water</h1>"
        "<p>By midday the sails filled with a steady western breeze. "
        "Dolphins raced along the bow while the crew charted their course by the sun. "
        "Clara opened her journal and wrote carefully about the shifting currents and clear skies.</p>"
        "</body></html>"
    )

    book.add_item(c1)
    book.add_item(c2)
    book.toc = (c1, c2)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1, c2]

    out = tmp_path / "starlight_compass.epub"
    epub.write_epub(str(out), book)
    return out


@pytest.fixture()
def sample_pdf(tmp_path: Path) -> Path:
    """Create a multi-page PDF with TOC bookmarks, running headers, and hyphenated text."""
    doc = pymupdf.open()
    doc.set_metadata({"title": "Notes on Celestial Navigation", "author": "Galileo Public"})

    pages = [
        (
            "Notes on Celestial Navigation\n"
            "Chapter 1: Measuring the Horizon\n"
            "Sailors have used the stars for centuries to determine their lati-\n"
            "tude across open oceans. A simple sextant measures the angle between "
            "a bright star and the sea horizon with remarkable precision.\n"
            "1"
        ),
        (
            "Notes on Celestial Navigation\n"
            "Consistent observations recorded at twilight allow navigators to plot "
            "their position reliably even when coastlines vanish behind the clouds.\n"
            "2"
        ),
        (
            "Notes on Celestial Navigation\n"
            "Chapter 2: Keeping Time at Sea\n"
            "Determining longitude requires an accurate marine chronometer set to "
            "a reference meridian. Comparing local solar noon against the clock "
            "reveals how far east or west a vessel has traveled.\n"
            "3"
        ),
    ]

    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)

    doc.set_toc(
        [
            [1, "Chapter 1: Measuring the Horizon", 1],
            [1, "Chapter 2: Keeping Time at Sea", 3],
        ]
    )

    out = tmp_path / "celestial_navigation.pdf"
    doc.save(str(out))
    doc.close()
    return out
