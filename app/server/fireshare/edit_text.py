"""The editor's text, drawn as transparent images.

The preview shows the same image the render lays over the video, so what is seen while
editing is what comes out, and nothing depends on which text filters an ffmpeg was built
with. The font is the app's own, kept in fonts/.
"""
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import video_edit

FONT = Path(__file__).parent / 'fonts' / 'Inter-ExtraBold.woff'

# In ems of the text's size, but for the first: the share of the frame a line may fill.
_WIDEST = 0.84
_PAD_X, _PAD_Y = 0.3, 0.12
_LINE = 1.15
_OUTLINE = 0.07
_RADIUS = 0.14
_BOX_ALPHA = 0.82
_DARK, _LIGHT = (4, 18, 35), (255, 255, 255)
# Joiners and variation selectors draw nothing by themselves.
_INVISIBLE = {0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F}


@lru_cache(maxsize=32)
def _font(size):
    return ImageFont.truetype(str(FONT), size)


@lru_cache(maxsize=2048)
def _drawable(char):
    """Whether the font has this character."""
    font = _font(32)
    return char.isspace() or bytes(font.getmask(char)) != bytes(font.getmask('\uffff'))


def undrawable(text):
    """The characters of text the font has no picture of, such as emoji."""
    return ''.join(dict.fromkeys(c for c in _clean(text) if not _drawable(c)))


def _clean(text):
    return ''.join(c for c in text if ord(c) not in _INVISIBLE)


def _wrap(text, font, widest):
    """text as lines no wider than this: broken at spaces, and inside a word only when
    the word alone is too wide."""
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        for word in paragraph.split(' '):
            longer = f'{line} {word}' if line else word
            if font.getlength(longer) <= widest:
                line = longer
                continue
            if line:
                lines.append(line)
            while len(word) > 1 and font.getlength(word) > widest:
                fits = next((n for n in range(len(word) - 1, 1, -1) if font.getlength(word[:n]) <= widest), 1)
                lines.append(word[:fits])
                word = word[fits:]
            line = word
        lines.append(line)
    return lines


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _behind(color):
    """What goes behind text of this colour: dark, or light behind a dark one."""
    red, green, blue = color
    return _LIGHT if 0.2126 * red + 0.7152 * green + 0.0722 * blue < 64 else _DARK


def draw(style, frame, transfer=None):
    """The image of a text (video_edit.normalize_text_style's) for a frame of this
    (width, height). transfer is an HDR video's, whose colours are written so that white
    is as bright as a white page beside the picture and not as the sun in it."""
    size = max(style['size'] * min(frame) / video_edit.TEXT_BASE, 4)
    font = _font(round(size, 2))
    lines = _wrap(_clean(style['text']), font, max(frame[0] * _WIDEST - 2 * _PAD_X * size, size))
    widths = [font.getlength(line) for line in lines]
    width = math.ceil(max(widths) + 2 * _PAD_X * size)
    height = math.ceil(len(lines) * _LINE * size + 2 * _PAD_Y * size)
    color = _rgb(style['color'])
    behind = _behind(color)
    ink, paper = _for_screen(color, transfer), _for_screen(behind, transfer)
    if style['back'] == 'box':
        # Drawn large and shrunk, for smooth corners.
        mask = Image.new('L', (width * 4, height * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width * 4 - 1, height * 4 - 1), radius=_RADIUS * size * 4,
                                               fill=round(255 * _BOX_ALPHA))
        image = Image.new('RGBA', (width, height), (*paper, 0))
        image.putalpha(mask.resize((width, height), Image.LANCZOS))
    else:
        image = Image.new('RGBA', (width, height), (*(paper if style['back'] == 'outline' else ink), 0))

    ascent, descent = font.getmetrics()
    baseline = (_LINE * size - ascent - descent) / 2 + ascent + _PAD_Y * size
    places = []
    for number, (line, length) in enumerate(zip(lines, widths)):
        spare = width - 2 * _PAD_X * size - length
        left = _PAD_X * size + {'left': 0, 'center': spare / 2, 'right': spare}[style['align']]
        places.append((line, (left, baseline + number * _LINE * size)))

    def layer(fill, stroke):
        over = Image.new('RGBA', image.size, (*fill, 0))
        pen = ImageDraw.Draw(over)
        for line, at in places:
            pen.text(at, line, font=font, fill=(*fill, 255), anchor='ls', stroke_width=stroke)
        return over

    if style['back'] == 'outline':
        image.alpha_composite(layer(paper, max(1, round(_OUTLINE * size))))
    image.alpha_composite(layer(ink, 0))
    return image


def place(text, image, frame):
    """Where the image of a text goes in the frame: its left, middle or right edge at x,
    as its lines are set, and its middle at y."""
    share = {'left': 0, 'center': 0.5, 'right': 1}[text['align']]
    return (round(text['x'] * frame[0] - image.width * share), round(text['y'] * frame[1] - image.height / 2))


# ── Colours in an HDR picture ────────────────────────────────────────────────

_WHITE_NITS = 203  # what BT.2408 has a white page at


def _for_screen(color, transfer):
    """An sRGB colour as the code values an HDR video of this transfer shows it with."""
    if transfer not in ('smpte2084', 'arib-std-b67'):
        return color
    red, green, blue = ((c / 255 / 12.92) if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in color)
    # BT.709 primaries as BT.2020's.
    wide = (0.6274 * red + 0.3293 * green + 0.0433 * blue,
            0.0691 * red + 0.9195 * green + 0.0114 * blue,
            0.0164 * red + 0.0880 * green + 0.8956 * blue)
    code = _pq if transfer == 'smpte2084' else _hlg
    return tuple(round(255 * min(max(code(c), 0.0), 1.0)) for c in wide)


def _pq(linear):
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    y = max(linear * _WHITE_NITS / 10000, 0) ** m1
    return ((c1 + c2 * y) / (1 + c3 * y)) ** m2


def _hlg(linear):
    # White at 75% signal, as BT.2408 has it.
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    e = max(linear, 0) * 0.265
    return math.sqrt(3 * e) if e <= 1 / 12 else a * math.log(12 * e - b) + c
