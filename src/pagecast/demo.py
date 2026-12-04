"""Bundled public-domain demo book generator (H. G. Wells, The Time Machine, 1895)."""

from __future__ import annotations

from pathlib import Path

from ebooklib import epub

_CHAPTER_1_HTML = """\
<html><body>
<h1>Chapter 1: Introduction</h1>
<p>The Time Traveller (for so it will be convenient to speak of him) was expounding a recondite
matter to us. His grey eyes shone and twinkled, and his usually pale face was flushed and animated.
The fire burned brightly, and the soft radiance of the incandescent lights in the lilies of silver
caught the bubbles that flashed and passed in our glasses.</p>
<p>Our chairs, being his patents, embraced and caressed us rather than submitted to be sat upon,
and there was that luxurious after-dinner atmosphere when thought runs gracefully free of the
trammels of precision. And he put it to us in this way — marking the points with a lean forefinger
— as we sat and lazily admired his earnestness over this new paradox and his fecundity.</p>
<p>"You must follow me carefully. I shall have to controvert one or two ideas that are almost
universally accepted. The geometry, for instance, they taught you at school is founded on a
misconception."</p>
</body></html>
"""

_CHAPTER_2_HTML = """\
<html><body>
<h1>Chapter 2: The Machine</h1>
<p>"There are really four dimensions, three which we call the three planes of Space, and a fourth,
Time. There is, however, a tendency to draw an unreal distinction between the former three
dimensions and the latter, because it happens that our consciousness moves intermittently in one
direction along the latter from the beginning to the end of our lives."</p>
<p>The thing the Time Traveller held in his hand was a glittering metallic framework, scarcely
larger than a small clock, and very delicately made. There was ivory in it, and some transparent
crystalline substance. He set the mechanism upon the little octagonal table in front of the fire,
and drew a chair close beside it.</p>
</body></html>
"""


def create_public_domain_demo_epub(output_path: Path) -> Path:
    """Write a short, 100% public-domain EPUB excerpt of *The Time Machine* (1895) for instant demos."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    book = epub.EpubBook()
    book.set_identifier("pagecast-public-domain-demo-time-machine-1895")
    book.set_title("The Time Machine (Public Domain Excerpt)")
    book.set_language("en")
    book.add_author("H. G. Wells")

    c1 = epub.EpubHtml(title="Chapter 1: Introduction", file_name="chap_01.xhtml", lang="en")
    c1.content = _CHAPTER_1_HTML

    c2 = epub.EpubHtml(title="Chapter 2: The Machine", file_name="chap_02.xhtml", lang="en")
    c2.content = _CHAPTER_2_HTML

    book.add_item(c1)
    book.add_item(c2)
    book.toc = (c1, c2)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1, c2]

    epub.write_epub(str(output_path), book)
    return output_path
