#!/usr/bin/env python3
"""Build index.html (repo, file fonts) and artifact.html (inline fonts) from parts."""
import base64, datetime as dt, html, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
def load_spine(name):
    svg = open(os.path.join(HERE, name)).read()
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    cols, height = float(m.group(1)), float(m.group(2))
    return svg, cols, round(height / 1.6)


SPINE, SPINE_COLS, SPINE_ROWS = load_spine('spine.seg.part')
# ---------------------------------------------------------------------------
# Poster type. Three layers per element, all of it plain CSS:
#
#   bloom  the whole block copied and blurred far past legibility, so the light
#          follows the SILHOUETTE OF THE BLOCK rather than each glyph — this is
#          the layer that makes it read as one lit object instead of lit letters
#   tight  a glow hugging each glyph, two stops of text-shadow
#   ink    the letterform itself, barely softened
#
# Tuned in tools/_page.html. Two things worth knowing before changing a number:
#
# The glows are NOT proportional to the type size. Measured across the sizes that
# were tuned by eye (110 / 40 / 24 / 20 / 16 / 14px), both radii come out near
# constant in px — the light belongs to the page, not to the glyph. So the bloom
# radius and the ink softness are absolute, and only the tight glow is in em,
# where it tracks the size loosely. A breakpoint therefore only changes font
# sizes; the light stays put.
#
# The colours live in sets, not in the roles. Mixing on this page is done by
# colour rather than by a second typeface, so a role points at a set and the set
# holds the three colours. Switching a role from 'a' to 'b' is one word.
# What goes in, not what comes out: the grain over the page is an overlay, and
# an overlay with noise centred on mid-grey is the identity only in the mean --
# what clips at the top of a channel's range never comes back, so every channel
# lifts a little. These values are pre-compensated, and land on #F28532 orange
# and #FDF48E yellow once the grain is over them.
COLOUR_SETS = dict(
    a=dict(ink='#f28030', glow='#fdf48a', bloom='#fdf48a'),
    b=dict(ink='#277c3c', glow='#fdf48a', bloom='#fdf48a'),
    c=dict(ink='#277c3c', glow='#e6e6e6', bloom='#e6e6e6'),   # the phone's hints
    d=dict(ink='#f28030', glow='#fdf48a', bloom='#fdf48a'),   # the reading: `a` here, not in every palette
)

# The type scale, from one step. BASE is the only text size anyone sets: every
# other one is this one resized, and what "resized" means is the whole of the
# rule below. Anything already relative — the em radii, the ratios, the
# unitless — carries over untouched. The two that must not carry over are
# tracking and leading, because type wants less of both the bigger it gets, so
# they are walked per pixel of size by TRACK and LEAD. Retune BASE and the
# whole ramp moves with it.
#
# `mark` is outside the ramp. It is a logotype at 110px, tuned on its own, and
# a rule fitted over a 12-to-20px range has nothing to say about it.
BASE = dict(soft=.9, glow=2.22, bloom=5.2, solid=.84,
            weight=400, ls=.035, lh=.98)
BASE_SIZE = 14
TRACK = .0091   # em of letter-spacing given back per px of size over the base
LEAD = .0164    # of line-height, likewise
WALK_STOP = 26  # px past which tracking and leading stop tightening
# poster size -> the size at NARROW, the ramp's own .857
TEXT_SIZES = dict(t24=(24, 20.6), t20=(20, 17.1), t18=(18, 15.4), t16=(16, 13.7),
                  t14=(14, 12), t12=(12, 10.3),
                  no=(16, 14),   # the segment numbers: 14 on a phone, not the ramp's 13.7
                  su=(18, 14))   # Sign up: 18 beside the spine, 14 on a phone
MARK_STEP = dict(size=(100, 84), soft=1.92, glow=.04, bloom=9, solid=.76)
MARK_TYPE = dict(weight=400, ls=-.055, lh=.8)


# The poster keeps its three columns -- corner type, spine, lecture -- from WIDE
# down to NARROW, and what makes room for them is everything getting smaller
# together: the spine and every text size slide from their poster size at WIDE
# to their small size at NARROW, on the same line. Stepping one and not the
# other is what made the type look shrunk against a spine that was not.
# Below NARROW the three columns do not fit at any size.
NARROW, WIDE = 760, 1440
# The spine goes further than the type does: it is the widest thing on the
# page, and every px it keeps is a px taken off the lecture beside it, which
# at .75 was squeezed into a strip one long word wide. The type stops at its
# small sizes, which are as small as it reads. The lens is read against the
# spine, so it shrinks by the spine's share.
SPINE_SMALL = .55   # the spine's width at NARROW, of its poster width
CELL = 9            # px per spine cell at WIDE and up
LENS, FEATHER = 100, 8   # the lens's diameter and blur at WIDE, px


def ramp(small, big):
    """A length that is `small` at NARROW, `big` at WIDE, straight between."""
    if small == big:
        return f'{big:g}px'
    slope = (big - small) / (WIDE - NARROW)
    return (f'clamp({small:g}px, calc({small:g}px + {slope:.5f} * (100vw - {NARROW}px)), '
            f'{big:g}px)')


def steps():
    out = dict(mark=dict(MARK_STEP))
    for name, size in TEXT_SIZES.items():
        out[name] = dict(size=size, **{k: BASE[k] for k in ('soft', 'glow', 'bloom', 'solid')})
    return out


def types():
    out = dict(mark=dict(MARK_TYPE))
    for name, size in TEXT_SIZES.items():
        # the walk was fitted up to about 26px; past that it keeps tightening
        # until the letters touch, so it stops there
        d = min(size[0], WALK_STOP) - BASE_SIZE
        out[name] = dict(weight=BASE['weight'],
                         ls=round(BASE['ls'] - TRACK * d, 4),
                         lh=round(BASE['lh'] - LEAD * d, 3))
    return out


STEPS = steps()
TYPE = types()

# The backlight. A fourth copy of the block whose pixels are never drawn: the
# filter takes only its alpha, fattens it (dilate), lets the letters bleed into
# each other (blur) and then cuts the result at a threshold (the colour matrix),
# so what comes out is ONE SILHOUETTE OF THE WHOLE BLOCK — not a box behind the
# lines, and not an outline per glyph. That silhouette is filled flat for the
# slab, blurred again for the halo, and the halo is merged over itself `stack`
# times: the same trick as writing one box-shadow N times, alpha accumulating
# until the edge stops being a gradient and starts being a thickness.
#
# Every radius here is in em, so the base's numbers are already the whole ramp:
# a backlight tuned at 14px is the same backlight at 20. Only the mark differs,
# for the same reason it differs above.
#
# ONE COLOUR, for every backlight on the page. It is not a per-step choice and
# there is no way to make it one: eight lecture blocks and four corners lit in
# four shades of almost-the-same-yellow is not a decision anyone makes on
# purpose, it is what happens when the knob exists.
BACKLIGHT_COLOUR = '#eae5ae'
BASE_BACK = dict(dilate=.15, merge=.075, hard=6.7, halo=.41, stack=13,
                 slab=.1, glow=.14)     # slab/glow are opacities; see above
MARK_BACK = dict(dilate=.065, merge=.06, hard=2, halo=.12, stack=4,
                 slab=.66, glow=.72)

# The palettes a reader can switch between, from the swatches under Sign up.
# The first is the page as it was drawn; the rest restate every colour on it.
# All of them reach the page as custom properties (theme_css), so a palette is
# one attribute on <html> and nothing is repainted by hand. `bg` is the page's
# gradient top, middle and foot; `panel` the two greens under the phone's
# panel; `spine` the drawing's four tones and the paper under its ▓.
THEMES = dict(
    green=dict(bg=('#66BF8C', '#92CA87', '#68C08D'), panel=('#8BC888', '#6CC18C'),
               sets=COLOUR_SETS, backlight=BACKLIGHT_COLOUR,
               grid='#cccccc', swatch=('#4FA56E', '#F28030'),
               spine=dict(orange='#F28532', cream='#F8BC60', yellow='#FDF48E',
                          hole='#86C689', paper='#FFFFFF')),
    # Two taken from the book, for reading: its warm paper with grey ink,
    # and its black pages with gold. One ink to a palette, as on the page as
    # drawn, and the same soft ink -- but the light round the letters kept
    # low, a shade off the ground rather than a colour of its own.
    paper=dict(bg=('#D3C7A9', '#D7CBAE', '#D2C6A8'), panel=('#D6CAAD', '#D3C7A9'),
               sets={k: dict(ink='#666a70', glow='#e7dec6', bloom='#e2d8bd') for k in 'abcd'},
               backlight='#e2d8be', grid='#C6BA9C', swatch=('#E6D6A8', '#666A70'),
               spine=dict(orange='#4A4843', cream='#9A968D', yellow='#E9E2D0',
                          hole='#CEC2A4', paper='#F2ECDD')),
    dark=dict(bg=('#1B1A18', '#22211F', '#1A1917'), panel=('#201F1D', '#1A1917'),
              sets={k: dict(ink='#b3aa90', glow='#2a2823', bloom='#262522') for k in 'abcd'},
              backlight='#22211f', grid='#353430', backlit=False,
              swatch=('#3C3A35', '#8E8672'),
              spine=dict(orange='#D6CBAC', cream='#6E6A61', yellow='#A89E84',
                         hole='#2E2D2A', paper='#5E5A51')),
)
THEME_DEFAULT = 'green'


def theme_vars(t):
    rgb = lambda h: ' '.join(str(int(h.lstrip('#')[i:i + 2], 16)) for i in (0, 2, 4))
    v = [f'--bg{i}:{rgb(c)}' for i, c in enumerate(t['bg'])]
    v += [f'--bg-p{i}:{rgb(c)}' for i, c in enumerate(t['panel'])]
    v += [f'--{s}-{k}:{c}' for s, cs in t['sets'].items() for k, c in cs.items()]
    v += [f'--sp-{k}:{c}' for k, c in t['spine'].items()]
    v += [f'--grid-line:{t["grid"]}', '--grid-img:url("data:image/svg+xml;utf8,'
          "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'><path d='M0 0H1M0 0V1' "
          f"fill='none' stroke='%23{t['grid'][1:]}' stroke-width='.05' "
          "stroke-dasharray='.14 .1'/></svg>\")"]
    return ';'.join(v)


def theme_css():
    """The default palette on :root, every other one on html[data-theme=...].
    The spine's cells carry their colour on an attribute, and a CSS property
    beats an attribute -- but only once a palette is chosen, so the drawn page
    matches nine thousand selectors against nothing. The backlight is a set of
    filters per palette, below."""
    base = THEMES[THEME_DEFAULT]
    out = [f':root{{{theme_vars(base)}}}']
    out += [f'html[data-theme="{n}"]{{{theme_vars(t)}}}'
            for n, t in THEMES.items() if n != THEME_DEFAULT]
    # Each palette's backlight is its own set of filters (backlight_defs),
    # and a chosen palette points the type at them by name. Recolouring one
    # set in place, from CSS or by attribute, is what WebKit -- every browser
    # on iOS -- would not reliably repaint: the light behind the type kept the
    # last palette's until a reload. A filter under another name it has to
    # draw afresh.
    roles = {**ROLES, **TEXT}
    small = [r for r in roles if STEPS[roles[r]['step']]['size'][0] != STEPS[roles[r]['step']]['size'][1]]
    mid = (NARROW + WIDE) // 2
    for n in THEMES:
        if n == THEME_DEFAULT:
            continue
        out += [f'html[data-theme="{n}"] .t-{r}{{--slabF:url(#bl-{roles[r]["step"]}--{n})}}'
                for r in roles]
        out.append(f'@media (max-width:{mid}px){{' + ''.join(
            f'html[data-theme="{n}"] .t-{r}{{--slabF:url(#bl-{roles[r]["step"]}-s--{n})}}'
            for r in small) + '}')
        out.append(f'@media (max-width:{NARROW}px){{html[data-theme="{n}"] .lec-close .t-lecx'
                   f'{{--slabF:url(#bl-t20-s--{n})}}}}')
    # The blurred layers have the same trouble another way: a colour change
    # repaints only the element's own box, and the blur that reaches past it
    # stays the last palette's -- a square edge round the logo's light until
    # something else redraws it. Each palette writes these filters its own
    # way, identical to look at (a trailing opacity(1) or two), so a change of
    # palette is a change of filter, and that repaints all of what it draws.
    for i, n in enumerate(n for n in THEMES if n != THEME_DEFAULT):
        x = ' opacity(1)' * (i + 1)
        h = f'html[data-theme="{n}"]'
        out += [f'{h} .t .bloom{{filter:blur(var(--bloomR)){x}}}',
                f'{h} .t .ink{{filter:blur(var(--soft)){x}}}',
                f'{h} .t-logo .bloom{{filter:blur(calc(var(--bloomR) * 1.414)){x}}}',
                f'{h} .t-logo .ink{{filter:blur(calc(var(--soft) * 1.414)){x}}}',
                f'{h} .t-logo .tight{{filter:drop-shadow(0 0 calc(var(--glowR) * .35) var(--glow)) '
                f'drop-shadow(0 0 var(--glowR) var(--glow)){x}}}']
    # A flat colour behind the type only matches the ground where the gradient
    # is that colour; on a dark page the rest shows as a paler slab, so a
    # palette can go without -- except on the numbers, which sit on the spine
    # and need it to be read there.
    out += [f'html[data-theme="{n}"] .t:not(.t-lecno) .slab{{visibility:hidden}}'
            for n, t in THEMES.items() if t.get('backlit') is False]
    out += [f'html[data-theme] .spine [fill="{c}" i]{{fill:var(--sp-{k})}}'
            for k, c in base['spine'].items()]
    out.append(f'@media not all and (max-width:{NARROW}px){{.themes.themes-m{{display:none}}}}')
    # One band, not three swatches: each palette's two colours in its own
    # square, ground then ink, and the ink blended on into the next ground.
    # The colours are a palette's `swatch`, a shade off its page's own, or the
    # band would vanish into the page it names. The squares are the band's
    # thirds with nothing of their own, until one is chosen and takes a dot.
    n = len(THEMES)
    stops = ','.join(f'{c} {(i + f) * 100 / n:.2f}%'
                     for i, t in enumerate(THEMES.values())
                     for c, f in zip(t['swatch'], (.2, .8)))
    out.append(f'.themes{{display:flex;--gap:16px;background:linear-gradient(90deg,{stops})}}')
    # sized on the same slide as the type, so a narrower window has a smaller band
    sq, dot = ramp(15, 22), ramp(5, 7)
    out.append(f'.themes button{{position:relative;width:{sq};height:{sq};border:0;border-radius:0;'
               'padding:0;background:none;cursor:pointer;touch-action:manipulation}')
    # (manipulation: two quick taps across the band are two choices, not the
    # double tap iOS zooms the page on -- and Safari keeps that zoom on reload)
    out.append('.themes button[aria-pressed=true]::after{content:"";position:absolute;'
               f'left:50%;top:50%;width:{dot};height:{dot};transform:translate(-50%,-50%);border-radius:50%;'
               'background:#fff}')
    # a taller target than the square; the squares already meet side to side
    out.append('.themes button::before{content:"";position:absolute;inset:-5px 0}')
    out.append(f'@media (max-width:{NARROW}px){{.themes button::before{{inset:0 -5px}}}}')
    out.append('.themes button:focus-visible{outline:2px solid var(--a-ink);outline-offset:3px}')
    # A phone has no bottom right corner: the band stands upright at the left
    # margin over the information panel, by the foot of the spine, smaller,
    # and steps aside while a lecture has the panel.
    out.append(f'@media (max-width:{NARROW}px){{.themes{{position:fixed;left:var(--pad);'
               'bottom:calc(var(--info-panel) + 19px);z-index:3;transition:opacity .3s ease,visibility 0s;'
               f'flex-direction:column;background:linear-gradient(180deg,{stops})}}'
               # gone, not only clear: iOS left a square of it showing through
               # the open lecture's date
               'body:has(.lec.open) .themes{opacity:0;visibility:hidden;pointer-events:none;'
               'transition:opacity .3s ease,visibility 0s .3s}'
               '.themes button{width:15px;height:15px}'
               '.themes button[aria-pressed=true]::after{width:4px;height:4px}}')
    return '\n  '.join(out)


def backlight(step, colour=BACKLIGHT_COLOUR):
    b = dict(MARK_BACK if step == 'mark' else BASE_BACK)
    b['slab'] = (colour, b['slab'])
    b['glow'] = (colour, b['glow'])
    return b


def stack_table(n, steps=64):
    """The alpha a layer reaches after being drawn over itself n times.

    Dense on purpose: the alpha coming in is the halo's flood opacity at most,
    around .14, so the whole curve is read out of its first tenth, and a table
    coarse enough to interpolate across that tenth bands the gradient.
    """
    n = max(1, round(n))
    return ' '.join(f'{1 - (1 - k / steps) ** n:.4f}' for k in range(steps + 1))


def bl_filter(fid, step, fs, colour=BACKLIGHT_COLOUR):
    b = backlight(step, colour)
    k = b['hard']
    d, g, h = b['dilate'] * fs, b['merge'] * fs, b['halo'] * fs
    return (f'<filter id="{fid}" x="-120%" y="-120%" width="340%" height="340%" '
            'color-interpolation-filters="sRGB">'
            f'<feMorphology data-bl="dilate" in="SourceAlpha" operator="dilate" radius="{d:.2f}" result="fat"/>'
            f'<feGaussianBlur data-bl="merge" in="fat" stdDeviation="{g:.2f}" result="soft"/>'
            '<feColorMatrix data-bl="hard" in="soft" type="matrix" result="sil" '
            f'values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 {k:g} {-k / 2:g}"/>'
            f'<feFlood data-bl="slab" flood-color="{b["slab"][0]}" flood-opacity="{b["slab"][1]:g}" result="sc"/>'
            '<feComposite in="sc" in2="sil" operator="in" result="slab"/>'
            f'<feGaussianBlur data-bl="halo" in="sil" stdDeviation="{h:.2f}" result="hb"/>'
            f'<feFlood data-bl="glow" flood-color="{b["glow"][0]}" flood-opacity="{b["glow"][1]:g}" result="hc"/>'
            '<feComposite in="hc" in2="hb" operator="in" result="halo0"/>'
            # Drawing the same halo N times over itself is 1-(1-a)^N on its
            # alpha and nothing else -- the colour is the same colour. So the
            # stack is a curve on one layer, not N composites of a region 11x
            # the size of the box, 45 times over. Same picture, one pass.
            f'<feComponentTransfer data-bl="stack" in="halo0" result="halo">'
            f'<feFuncA type="table" tableValues="{stack_table(b["stack"])}"/>'
            '</feComponentTransfer>'
            '<feMerge><feMergeNode in="halo"/>'
            '<feMergeNode in="slab"/></feMerge></filter>')


def backlight_defs():
    """One filter per step, plus a second one per step whose size changes under
    the breakpoint — a filter cannot read a custom property, so the small screen
    needs its own radii rather than a scaled variable."""
    out = []
    # and a set for each other palette, in its colour, under its own names
    # (see theme_css): the drawn page's set keeps the plain ones
    for name, t in THEMES.items():
        sfx, colour = ('', BACKLIGHT_COLOUR) if name == THEME_DEFAULT else (f'--{name}', t['backlight'])
        for step, st in STEPS.items():
            big, small = st['size']
            out.append(bl_filter(f'bl-{step}{sfx}', step, big, colour))
            if small != big:
                out.append(bl_filter(f'bl-{step}-s{sfx}', step, small, colour))
    out.append(PEEK_GROUND)
    return ('<svg width="0" height="0" aria-hidden="true" '
            'style="position:absolute"><defs>' + ''.join(out) + '</defs></svg>')


# The ground a peeking head sits on (see html.peek): the page's green, drawn to
# the outline of the type -- its alpha, glow included, cut hard so the faint
# edge of the bloom does not count, grown out, then softened. The colour is a
# custom property the script sets from where on the screen the head is.
PEEK_GROUND = (
    '<filter id="peek-ground" x="-15%" y="-80%" width="130%" height="260%" '
    'color-interpolation-filters="sRGB">'
    '<feComponentTransfer in="SourceAlpha"><feFuncA type="linear" slope="3" intercept="-.3"/>'
    '</feComponentTransfer>'
    '<feMorphology operator="dilate" radius="16"/>'
    '<feGaussianBlur stdDeviation="8" result="shape"/>'
    '<feFlood class="peek-flood"/>'
    '<feComposite in2="shape" operator="in" result="ground"/>'
    '<feMerge><feMergeNode in="ground"/><feMergeNode in="SourceGraphic"/></feMerge>'
    '</filter>')


# Where everything sits, and the whole of what it takes to move it. `at` is one of
# the four corners; a corner stacks its roles in this order and aligns them to the
# edge it is pinned to, so the right-hand corners are right-aligned without being
# told. `gap` is the space above a role when it follows a sibling in the same
# corner. `step` names a row of STEPS, `set` a row of COLOUR_SETS. width caps the
# measure in ch so it survives a size change. `ls` and `lh` override the step's
# tracking and leading for that role alone. Roles that name the same `box` are
# wrapped together in a div of that class inside their corner, so the corner
# can place them as one: on a phone, `info` is the panel at the foot.
CORNERS = ('head', 'head-r', 'foot', 'foot-r')
ISSUE_URL = 'https://te-editions.com/issue-4'
# The series' own sign-up, in the top right; each lecture keeps its own too.
# Every sign-up link leaving the site says so, so Luma counts it as from here.
UTM = 'utm_source=lectures-site'
def tagged(url):
    if not url.startswith('http'):
        return url
    return url + ('&' if '?' in url else '?') + UTM
# The series' introduction in Chinese, on WeChat; under the Sign up, top right.
ZH_INTRO = 'https://mp.weixin.qq.com/s/3zRWL0-avnhfWiduV4IL3w'
SERIES_SIGNUP = tagged('https://luma.com/user/teeditions')
# The Reading Room: per-lecture ciphertext made by tools/seal.js. A lecture that
# has an entry in it swaps its Sign up for the lock (signup_html); without the
# file the page builds as before.
_sealed = os.path.join(HERE, 'reading-room.sealed.json')
ROOM = json.load(open(_sealed)) if os.path.exists(_sealed) else None

ROLES = dict(
    logo=dict(at='head', step='mark', set='a'),
    join=dict(at='head-r', step='su', set='a', href=SERIES_SIGNUP),
    joinzh=dict(at='head-r', step='t12', set='a', href=ZH_INTRO),   # under it
    # The te editions chip, the title and the subtitle head the written
    # column, over the Intro, and are one link to the issue: roles that name
    # the same `href` are wrapped in one <a>. No widths: the column's measure
    # is --col, the same as the lectures' side, and nothing is broken by hand.
    edition=dict(at='foot', step='t14', set='a', box='info', href=ISSUE_URL),
    title=dict(at='foot', step='t24', set='a', gap=10, ls=-.035, lh=.88, box='info',
               href=ISSUE_URL),
    tag=dict(at='foot', step='t12', set='a', gap=6, box='info', href=ISSUE_URL),
    desc=dict(at='foot', step='t14', set='d', gap=32, box='info'),
    facts=dict(at='foot', step='t14', set='d', gap=21, box='info'),
)


# Type that is not pinned to a corner: the lecture blocks along the spine. Same
# four-layer machinery, same steps and colour sets as the poster roles — the
# only difference is that nothing places them, the spine does.
TEXT = dict(
    lecd=dict(step='t14', set='d'),              # the date and time
    lecw=dict(step='t16', set='a', gap=10),      # who: under the date, over the title
    lect=dict(step='t20', set='a', gap=-4, lh=1),  # close under who: the two are one thing
    lecno=dict(step='no', set='a'),
    lecl=dict(step='t14', set='a', gap=4),   # a chip, the size of the Intro's
    lecb=dict(step='t14', set='d', gap=6),
    lecbio=dict(step='t14', set='d'),           # a speaker's bio, beside their portrait
    leccap=dict(step='t12', set='d'),           # a caption, under its picture
    lecs=dict(step='t16', set='a', gap=30),
    lecx=dict(step='t20', set='a'),              # the close; its size is set in LEC_CSS
    viewt=dict(step='t14', set='a'),             # the Spine / Calendar switch, top centre
    schedh=dict(step='t14', set='a'),            # SAT / SUN over the columns
    roomin=dict(step='t14', set='a'),            # the code field's box and what is typed in it
    roomgo=dict(step='t14', set='a'),            # Open: a filled box, its word in the glow's yellow
    roomcn=dict(step='t14', set='a'),            # Cancel: its box and its word
    cue=dict(step='t12', set='c', lh=1),         # the phone's two hints, in the other colours      # Sign up, the size of the speaker's name
)

# Where each lecture's Sign Up button goes. One link for the series unless a
# lecture names its own with `signup=`.
SIGNUP = '#'
# The time is its own field, not part of `when`: the series is one time of day,
# but a lecture that falls on the other side of a clock change is not.
TIME = 'New York / 9am EDT\nLondon / 2pm BST'
TIME_GMT = 'New York / 9am EDT\nLondon / 1pm GMT'
TIME_EST = 'New York / 8am EST\nLondon / 1pm GMT'
TIME_EST9 = 'New York / 9am EST\nLondon / 2pm GMT'

# One row per segment of the spine, top to bottom: segment 0 is the top vertebra.
# `when`, `who` and `lang` are one line each; `what` is the title; `about` is prose, and
# a blank line in it starts a paragraph, exactly as in COPY.
# `lang` is the line under the speaker, and belongs with the detail rather than
# the head: it is what you need once you have decided to come.
# `cover` is optional: the image on the lecture's card in the calendar view,
# a path under images/lectures/ like `pics` (3:2 crops best); without it the
# card takes the first of `pics`.
# `pics` (2-3 images from the lecture) and `speakers` are optional; both sit in
# the detail under `about`. Paths are under images/lectures/, where the
# originals are kept as they came: 'lecture images/' and 'speakers portrait/'. A lecture with two
# speakers lists two: speakers=[dict(face='06-hsu.jpg', bio='...'), dict(...)].
# `bio` is prose like `about`.
# `pic_caps` is optional: one caption per entry of `pics`, in the same order
# (None for a picture without one), set under its picture. `pics_cap` is one
# caption for the pictures together, set under the last. Both are prose like
# `bio`: `*text*` is italic.
# `until` is the last day a lecture's replay is offered (an ISO date). It is
# written on the replay's entry and on its page, and ends what a browser keeps.
# `replay` is optional: a YouTube video id. The recording sits above `about` as a
# poster frame, and is loaded only when it is played (REPLAY_JS).
LECTURES = [
    dict(when='Oct 10', who='Victoria Soyan Peemot',
         what='Horses and Songs: Multispecies Rhythm and Voice in Inner Asia',
         lang='English',
         signup='https://luma.com/nm7vu01t',
         until='2026-12-10',
         about='When Tyva people say that the horse is everything in life, this is not a metaphor—it comes from the lived experience of the people who have been mobile pastoralists for millennia, whose lives and identities have been continuously shaped by horses. Drawing on her personal experience and research among mobile pastoralists between the Altai and Sayan mountain ranges in the transnational region of Inner Asia, Dr. Victoria Soyan Peemot explores how Tyvan understandings of voice, sound, and music are rooted in multispecies relationships, with a particular focus on human-equine belonging.\n\nHer research brings together horses and their rich sound world with the people and land to which they co-belong. The lecture discusses how the rhythms and lyrics of Tyvan songs and Tyvan ways of understanding the human voice itself emerge from belonging to the land and cohabiting it with other beings.',
         pics=['lecture images/1-1.JPG', 'lecture images/1-2.jpg'],
         pic_caps=['East Taiga, northern Mongolia, June 2023. Photo: Stanislav Krupař',
                   'Naadam, Mongolian traditional festival. Photo: A.Duurenjargal'],
         speakers=[dict(face='speakers portrait/01 Victoria.jpeg', bio='Victoria Soyan Peemot is a senior researcher, community advocate, and member of the Soyan kinship group from the Tyva Republic, raised at the Tyvan-Mongolian borderland in a livestock herding family. Her research weaves together Tyva transnational kinship, multispecies relations, and the continuity of pastoralist lifeways and is guided by aaldaar, the Tyvan customary practice of relational reciprocity that extends to land and other-than-human beings.\n\nShe holds a PhD in History and Cultural Heritage Studies from the University of Helsinki (2021). Her book *The Horse In My Blood* (2024) explores human-horse-homeland relationships and histories of state violence. Her second book *Songs of Tyva: A Guide to Tyvan Culture and Language* (2026) draws on emplaced storytelling through folk songs and photographs of the featured homelands. Her broader work engages ethnographic museum collections across Europe, decolonizing archives, and the return of ancestral stories to the communities they belong to.')]),
    dict(when='Oct 11', who='Wantanee Siripattananuntakul',
         what='If There’s No Reply, Is That Silence Still Love?',
         lang='English',
         signup='https://luma.com/3zuyg46f',
         until='2026-12-11',
         about='Wantanee Siripattananuntakul has lived with Beuys, an African grey parrot, since 2013. After more than a decade together, she has come to know Beuys’ voices, movements, routines, fears, and desires. She has also kept Beuys’ feathers, images, objects, and documents, and turned to science to learn how parrots see, hear, and navigate the world. Yet the more she knows about Beuys, the more aware she becomes of what she cannot know: what the world is like for Beuys.\n\nThat distance extends beyond her relationship with Beuys into her wider artistic practice: when she reconstructs what is no longer there from what remains, traces histories she was never there to witness, or measures a distance exactly and still finds that the number cannot tell her what that distance means. Wantanee keeps looking anyway. She is no longer only asking what she can know, but what makes her think she has received an answer. What makes something an answer, and who decides? And if there is no reply, how does she know that what she calls silence is silence at all?',
         pics=['lecture images/2-1.jpg'],
         pic_caps=['Beuys. Photo: Wantanee Siripattananuntakul'],
         speakers=[dict(face='speakers portrait/02 Wantanee.jpg', bio='Wantanee Siripattananuntakul is a Thai contemporary artist working across video, installation, sculpture, sound, and text. Her practice moves between inquiries into economic and political structures and questions of perception that extend beyond human experience. These concerns coexist within her practice, intersecting or remaining distinct depending on the conditions of each project. Her long-standing engagement with inequality, systems of value, and ideological structures often begins with particular political or economic conditions.\n\nAlongside this, her shared life with Beuys, an African grey parrot she has lived with since 2013, has gradually altered the way she approaches questions of perception and position, leading to broader investigations of how other species perceive and orient themselves within worlds that humans can never fully access.')]),
    dict(when='Oct 17', who='Terezie Štindlová',
         what='Do We Need Zoos?',
         lang='English',
         signup='https://luma.com/clizyb3n',
         until='2026-12-17',
         about='Do we need zoos? Why do we enjoy looking at animals? What lies behind the simple human desire to feel connected to animals? These are the questions Terezie Štindlová set out to ask through her platform [[ZOO Index]], an open archive of visual and textual zoo related material questioning its relevance in contemporary society. In this lecture, Terezie traces the development of [[ZOO Index]] from her initial interests in Zoo design and architecture toward broader questions about human ways of relating to animals, following this thinking as it takes shape through the publication process, the collaborations behind it, and the project’s possible futures.\n\nBefore the talk, the session opens with a short excerpt from a sound piece by artist Qihang Li, an immersive soundscape originally composed for ZOO Index’s book launch in Amsterdam.',
         pics=['lecture images/3-1.jpeg', 'lecture images/3-2.png'],
         pic_caps=[None, '*ZOO Index Reader (Volume 1)*, published in 2024. Editor: Terezie Štindlová'],
         speakers=[dict(face='speakers portrait/03 Terezie.jpg', bio='Terezie Štindlová is a designer and one half of a non-workaholic studio Day Shift Office. She’s an author of the online platform and a publication *[[ZOO Index]]*, which examine the (un)relevance of zoos in contemporary society, how they shape our gaze towards nonhuman animals and by extension, ourselves and one another. In her research she’s also looking for links between zoos and current office culture; shedding light on the power dynamics of labour and control exerted through (human) design. She graduated from Werkplaats Typografie in 2023 and is currently based in Amsterdam.')]),
    dict(when='Oct 24', who='Boria Sax (Guest Moderator: Ruoyi Shi)',
         what='Stories, Poetry, and Birdsong',
         lang='English',
         signup='https://luma.com/r415f2wl',
         until='2026-12-24',
         about='Boria Sax has long studied how animals have moved through human culture, stories, and mythology. This lecture argues that birdsong is similar to the poetry of Dylan Thomas or John Ashbery, where there is almost no literal meaning but a great deal of suggestiveness. Human beings organize experience primarily through storytelling, which serves, among other things, to construct identities, build communities, teach lessons, and set goals. Animals from wolves to fireflies are also constantly exchanging messages. This is especially apparent in birds, for whom songs and calls are used for courtship, proclaiming territory, issuing warnings, and affirming bonds, all of which are also central motifs in the tales told by human beings.\n\nThese vocalizations also resemble human stories in that they modulate their tempo for purposes such as the building or release of dramatic tension. They differ from human stories, and even more from products of artificial intelligence, in that they are profoundly embedded in the world to a point where the question of “truth” or “falsity” can become irrelevant.\n\nThe lecture will be joined by artist Ruoyi Shi as guest moderator.',
         pics=['lecture images/4-1.jpg', 'lecture images/4-2.JPG'],
         pic_caps=['Simon de Myle, *Noah’s Ark on Mount Arafat*, Flanders, 1570.',
                   'Edward Hicks, *The Peaceable Kingdom*, United States, c. 1937.'],
         speakers=[dict(face='speakers portrait/04 Boria Sax.jpg', bio='Boria Sax is the author of 20 books, mostly on animals in human culture, including *Avian Illuminations: A Cultural History of Birds*, *City of Ravens*, and *The Mythical Zoo: Animals in Myth, Legend, and Literature*. His books have been widely translated including eight into either simplified or traditional Chinese. He teaches at Sing Sing prison and in the graduate English program of Mercy University.'),
                   dict(face='speakers portrait/04 Ruoyi Shi.png', bio='Ruoyi Shi is an interdisciplinary artist based in Los Angeles. Inspired by ancient tales and rituals intertwined with language, habits, and societal norms, she combines humor and fiction to construct her poetic narratives. Her work explores the interface between nature and artificial existences, as well as the notion of truth and its fabrications. Studying the linguistic connection between translation and birds, or bird-like creatures, from both nature and mythology, she expands beyond concepts of language into questions of transformation, migration, and belief.')]),
    dict(when='Oct 25', time=TIME_GMT, who='Robert Zhao Renhui',
         what='Seeing Forest: Encounters, Evidence and Ways of Knowing',
         lang='English',
         signup='https://luma.com/o544mqdl',
         until='2026-12-25',
         about='How do we come to know a forest through the encounters we have within it? Similar questions extend across Robert Zhao Renhui’s practice: what can we know from what we observe and document, and how much can such evidence really tell us?\n\nIn this lecture, Robert shares the fieldwork and artistic processes behind his investigations into Singapore’s secondary forests. Moving between the [[Institute of Critical Zoologists]] which he founded in 2018 and his project *Seeing Forest*, he traces how repeated visits, camera observations and found objects become photographs, moving images, installations and publications. Through stories from the field, this lecture reflects on what images reveal, what remains uncertain, and how sustained attention can change our understanding of the lives and histories that make up a place.',
         pics=['lecture images/5-1.jpg', 'lecture images/5-2.jpg'],
         pic_caps=['“I was told by the local boys in the township that the bears frequent the rubbish dump. I put 2 cameras looking at the rubbish dump for 2 months,” Hampi, 2025. Photo: Robert Zhao Renhui',
                   'Muntjac in Izu Oshima Zoo, where in 1970, a storm broke the fence and they escaped. Today, more than 19500 muntjacs roam this part of Tokyo, 2025. Photo: Robert Zhao Renhui'],
         speakers=[dict(face='speakers portrait/05 robert zhao renhui.jpg', bio='Robert Zhao Renhui is a Singaporean artist whose work examines the complex relationships between humans and non-human life. Working across photography, video, installation, and research-based projects, he investigates secondary forests, invasive species, and landscapes shaped by disturbance. His long-term projects explore how animals adapt within environments altered by colonial histories, urban expansion, and industrial development. He is the founder of the Institute of Critical Zoologists and lives and works in Singapore.\n\nZhao represented Singapore at the 60th Venice Biennale (2024) with *Seeing Forest*, a multi-year study of a secondary forest in Singapore. Recent projects include *5 Albizias* (Singapore/Maluku), research on sloth bears in Hampi (India), water deer in the United Kingdom, and urban deer in Tokyo. Through sustained observation and fieldwork, he challenges distinctions between native and invasive, natural and artificial, proposing instead that disturbance itself becomes habitat.')]),
    dict(when='Oct 31', time=TIME_GMT, who='Oscar Salguero',
         what='The Rhizomatic Archive: Interspecies Library',
         lang='English',
         signup='https://luma.com/ek6lzccj',
         until='2026-12-31',
         about='Interspecies Library is an independent archive launched in a Brooklyn apartment in 2019, as an experiment in mapping a growing, species-wide fascination with more-than-human worlds. In this lecture, founder and curator Oscar Salguero traces the story of this living archive, from informal salon-style gatherings to large-scale gallery exhibitions, original book commissions and limited editions, and, more recently, collaborations to develop an itinerant version of the library that brings these works into new environments and cross-pollinating dialogues.\n\nToday, the archive stewards over 500 volumes by international artists and independent presses, documenting how the book, an ancient human technology, continues to serve as a portal to imagining and embodying shared fungal, bacterial, plant, animal, and viral futures.',
         pics=['lecture images/6-1.jpg', 'lecture images/6-2.jpg'],
         pics_cap='The books from the Interspecies Library. Image courtesy of Oscar Salguero',
         speakers=[dict(face='speakers portrait/06 oscarsalguero.jpg', bio="Oscar Salguero is an independent curator and researcher based in Queens, NY. He is the founder of [[Interspecies Library]], the first archive of artists' books exploring alternative interspecies futures. Salguero curated Interspecies Futures [IF] at Center for Book Arts (2021), and NEO MINERALIA at Center for Craft (2023). His latest curatorial work is Journal of Therolinguistics, an exhibition exploring the poetic study of nonhuman languages, which was presented at Descanso Gardens in California from March 25 to July 5, 2026.")]),
    dict(when='Nov 7', time=TIME_EST, who='许哲瑜 Hsu Che-Yu & 陈琬尹 Chen Wan-Yin',
         what='Specimen of Suffering',
         lang='Chinese (with Zoom translated captions)',
         signup='https://luma.com/event/evt-I5aICYx7KZLnxSw',
         until='2027-01-07',
         about='This lecture moves from a mallard at Natural History Museum Rotterdam, killed after flying into a glass panel, to the Przewalski’s horses of Mongolia; from the Nazi-era attempt to breed back the extinct Tarpan, to the beasts executed at Taipei Yuan-Shan Zoo during wartime; and on to the pathological specimens held at Amsterdam’s Museum Vrolik—research the artist has pursued across moving image, writing, archival research, and near-forensic methodologies.\n\nTheir works keep asking: how do specimens reconstruct memory? How do they conceal historical violence, or become monuments to their own suffering? This lecture invites us to reconsider how museums, science, and political ideology shape the stories behind these specimens. Beyond this, Hsu and Chen will also discuss the research behind their essay *Suffering and the Specimen*, and drawing on their own works, to trace how these histories move between fieldwork, archival material, and working method.',
         pics=['lecture images/7-1.jpg', 'lecture images/7-2.jpg'],
         pic_caps=['Hsu Che-Yu and Chen Wan-Yin’s lecture performance *Zoo Hypothesis* (《動物園假說》), presented in Frankfurt.',
                   'Przewalski’s Horses through a telescope; Screenshot from *Demarcation* (《劃線》). Image courtesy of Hsu Che-Yu and Chen Wan-Yin'],
         speakers=[dict(face='speakers portrait/07-Hsu Che-Yu.jpeg', bio='许哲瑜 Hsu Che-Yu is an artist who lives and works in Taipei and Amsterdam. He studied at the Graduate Institute of Plastic Arts at Tainan National University of the Arts, where he received his master’s degree in 2014. He participated in several international postgraduate programs: 2019-2020 at HISK (Higher Institute for Fine Arts) in Ghent; 2020-2022 at Le Fresnoy—Studio national des arts contemporains in Tourcoing; 2022-2024 at the Rijksakademie van Beeldende Kunsten in Amsterdam.\n\nHis practice includes video works, animations, VR works, and installations. A central theme is the intertwining of media, memory, and the body. Typical is his collaboration with forensic 3D scanning teams, whose technologies he transfers into artistic processes in order to renegotiate historical events, political traumas, or biographical narratives. He has been working closely with writer Chen Wan-Yin since 2014.'),
                   dict(face='speakers portrait/07-Chen Wan-Yin.jpeg', bio='陈琬尹 Chen Wan-Yin is a writer whose practice investigates the technological and biopolitical production of memory. She is a key conceptual collaborator in Hsu Che-Yu’s practice and has been shaping its research-driven artistic methodology since 2014. Together they co-authored *aberrant archive 2015-2025* (dmp editions, Taipei), a publication documenting their decade-long artistic alliance examining post-martial law Taiwanese histories through moving images, text and technological reconstructions. She is currently a PhD candidate in Modern and Contemporary Art at Vrije Universiteit Amsterdam.')]),
    dict(when='Nov 8', time=TIME_EST, who='沙爽 Sha Shuang',
         what='Writing a Cow: From Surveillance Data to Fiction',
         lang='Chinese (with Zoom translated captions)',
         signup='https://luma.com/event/evt-nM4qZM7TCLIBj6Z',
         until='2027-01-07',
         about='Every cow on the farm has its own number. How much it eats, how far it walks, when it goes into heat, how much milk it gives—all of it is quietly logged by the machines. In 2021, Sha Shuang spent six months at an animal-monitoring data company in Xundian, Yunnan, working alongside a team of programmers. Months of fieldwork left her with a realization: the production system of a cattle farm and human social life aren’t so different after all—both made of bodies, labor, reproduction, care, and the daily experience of being logged and managed by one system or another.\n\nHer essay *Finding the Steppes* grew directly out of these field experiences. This lecture begins with that piece of semi-fiction, tracing why she moved from “monitoring cows” to “writing cows,” and how years of fieldwork among dairy cows, grasslands, milk, data, and ecological systems slowly found their way into her art practice.',
         pics=['lecture images/8-1.png', 'lecture images/8-2.JPG'],
         pics_cap='Image courtesy of Sha Shuang',
         speakers=[dict(face='speakers portrait/08 Sha Shuang.jpg', face_w=100, bio='沙爽 Sha Shuang is an artist based in Shanghai. Her practice focuses on public space, site-specific engagement, and the intricate relationships between humans, animals, the environment, and production systems. Spanning publishing, painting, moving image, installation, and social practice, her work often develops through fieldwork, interviews, workshops, and collaborative co-creation.\n\nGrounded in concrete lived experiences and local contexts, she addresses issues of standardization, fluidity, relationships, change, memory, and community. In recent years, starting from dairy cows, her research has expanded into dairy production, data monitoring, and ecosystems, translating her fieldwork into moving images, installations, publications, and public programs.')]),
    dict(when='Nov 28', time=TIME_EST9, who='Yi Xin Tong 童义欣',
         what='Are Fish More Intelligent, Beautiful, and Romantic Than Humans? \u2014 Angling for Nonartificial Intelligence',
         lang='Chinese (with Zoom translated captions)',
         signup='https://luma.com/9c56vo7r',
         until='2027-01-28',
         about='Starting with fish, this lecture considers how humans define intelligence and aesthetics. Drawing on projects from 2013 to 2026, Yi Xin Tong shares how he has spent time with fish in nature, sensing and imagining their ways of being through the body and letting them stand as allegorical mirrors for humans. Surf fishing keeps Tong at the water\u2019s edge, where he lures research topics and poems up from depths he cannot fathom.\n\nA fisherman for over a decade, Tong has turned a GoPro into a lure, kept a journal of hundreds of trips, and admits that most days, the fish win. The lecture asks whether species can be compared, who we are as a species, and where our future might lie.',
         pics=['lecture images/9-1.jpg', 'lecture images/9-2.jpg', 'lecture images/9-3.jpg'],
         pics_cap='Image courtesy of Yi Xin Tong.',
         speakers=[dict(face='speakers portrait/09 Yi Xin Tong.jpg', face_w=100, bio='童义欣 Yi Xin Tong was born on Mount Lu and works in New York. Tong\u2019s practice spans object, video, and mark-making, creating poetic gestures that engage questions of time, existence, and meaning. Nature, especially fish species and marine environments, is an important point of reference. Sensitive, playful, and unexpected, Tong\u2019s work pursues moments of intimacy, transcendence, and quiet reflection. Tong\u2019s work has been recently exhibited at imagokinetics, Rockbund Art Museum, By Art Matters Museum, Palais de Tokyo, Today Art Museum, Hessel Museum of Art, MACA Art Center, UCCA Center for Contemporary Art, Para Site, Vanguard Gallery, and Candice Madey. In 2021, he was awarded the inaugural Choi Foundation Prize for Contemporary Art. Tong is an assistant professor at Pratt Institute.')]),
]

# The calendar's cards: images/Calendar/01.png .. 09.png, one per lecture in
# the order above (paths here are under images/lectures/, hence the ..).
for _i, _lec in enumerate(LECTURES):
    _lec.setdefault('cover', f'../Calendar/{_i + 1:02d}.png')



def at_corner(corner):
    """The roles pinned to one corner, in the order they are declared."""
    return [r for r in ROLES if ROLES[r]['at'] == corner]


# Paint order, back to front. `core` is the same letterform as `ink` with no
# blur on it, laid over the top: `ink`'s blur never reaches full opacity on a
# stroke narrower than about four times its radius, so at 14px the yellow under
# it came through and the stroke's middle read #f5933f instead of the orange it
# was given. The blurred copy is now only the fringe; the middle is the colour.
LAYERS = ('slab', 'bloom', 'tight', 'ink', 'core')

# Grain over the whole page. feTurbulence's fractalNoise comes out with a mean of
# 0.732, not 0.5, and `overlay` is only the identity at 0.5 — left alone a grain
# this strong lifts the background by about +14 per channel and shifts its hue.
# The transfer below recentres it, so the grain is texture and nothing else and
# the gradient renders the colours it is given.
# cell is the grain's size in DEVICE px, whatever the screen: the tile is `tile`
# units wide and shown at tile/dpr css px (see .grain), so a unit is one device
# pixel on a phone as on a desktop -- at a fixed css size it was three times
# as coarse at 3x. Drawn 1:1, never resampled, which is what read as mosaic.
GRAIN = dict(cell=2.2, tile=96, opacity=.9, mean=.732)


def grain_url():
    """The grain as a real bitmap (tools/grain.png: the feTurbulence tile below,
    rendered once at 1 unit = 1 px, grey + alpha). As an SVG background iOS Safari
    rasterises it at CSS px and scales it up by the dpr, so on a 3x phone the grain
    came out three times coarse and blocky; a bitmap is drawn 1:1 in device px.
    The numbers in GRAIN are what the tile was rendered with:
      feTurbulence fractalNoise baseFrequency 1/cell, numOctaves 2, stitchTiles,
      saturate 0, feFunc{R,G,B} linear slope 1 intercept 0.5 - mean."""
    import base64, pathlib
    png = (pathlib.Path(__file__).parent / 'grain.png').read_bytes()
    return 'url("data:image/png;base64,' + base64.b64encode(png).decode() + '")'


def type_css():
    """One block per role: its own colours and radii as custom properties, which
    the three shared layer rules read."""
    out = []
    for role, r in {**ROLES, **TEXT}.items():
        s, st = r['set'], STEPS[r['step']]
        v = [f"--ink:var(--{s}-ink)", f"--glow:var(--{s}-glow)", f"--bloom:var(--{s}-bloom)",
             f"--solid:{st.get('solid', 1)}",
             f"--fs:{ramp(st['size'][1], st['size'][0])}", f"--soft:{st['soft']}px",
             f"--glowR:{st['glow']}em", f"--bloomR:{st['bloom']}px",
             f"--slabF:url(#bl-{r['step']})"]
        t = TYPE.get(r['step'])
        if t:
            v += [f"--w:{t['weight']}", f"--ls:{r.get('ls', t['ls'])}em",
                  f"--lh:{r.get('lh', t['lh'])}"]
        if 'width' in r:
            v += [f"--maxw:{r['width']}ch"]
        if r.get('gap'):
            v += [f"--gap:{r['gap']}px"]
        out.append(f".t-{role}{{{';'.join(v)}}}")
    return '\n  '.join(out)


def type_css_small():
    """The size itself slides (see ramp), but a filter cannot read a custom
    property, so the backlight is built twice and swaps halfway down the slide.
    Every other radius is absolute, or in em and follows on its own."""
    return ''.join(f".t-{role}{{--slabF:url(#bl-{r['step']}-s)}}"
                   for role, r in {**ROLES, **TEXT}.items()
                   if STEPS[r['step']]['size'][0] != STEPS[r['step']]['size'][1])


# The measure is capped against the viewport as well as in ch: the poster's
# blocks are max-content and pinned to a corner, so on a narrow screen a measure
# set in ch would simply run off the edge.
TYPE_CSS = '''.t{--fit:var(--col-fit, calc(100vw - 2 * var(--pad) - var(--tools,0px)));
    position:relative;margin:0;color:var(--ink);font-size:var(--fs);
    max-width:min(var(--maxw,var(--fit)),var(--fit))}
  .t>*{margin:0;font-family:var(--font-sans);font-weight:var(--w);font-size:var(--fs);
    letter-spacing:var(--ls);line-height:var(--lh);
    max-width:min(var(--maxw,var(--fit)),var(--fit))}
  /* Only the first layer is in flow; the other three are laid over it, so the
     box is the size of the text and the light spills outside it. */
  .t>*+*{position:absolute;inset:0}
  /* The layers must agree to the pixel, and a paragraph's own margin is enough
     to break that: the in-flow layer lets it collapse THROUGH, while the three
     absolute ones are block formatting contexts and keep it inside, so their
     text lands a whole margin lower than the slab drawn behind it. Zero it here
     — on every layer at once — and say what the gap between paragraphs is. */
  .t>*>*{margin:0}
  .t>*>p+p{margin-top:.75em}
  /* A chip labels what follows it: a small pill, drawn in the text's own
     colour on every layer, so it takes the same glow as the words. */
  .t>*>*+.chip{margin-top:1.5em}
  .t>*>.chip+p{margin-top:.4em}
  /* Centred on the letters themselves, not on the line box: text-box trims
     the box to the cap height above and the baseline below, so equal padding
     is equal space round the capitals at every size. Padding the line box
     instead could only be tuned by eye, and what was right at one size was a
     pixel out at the other. Where text-box is not supported, the old uneven
     padding stands in. */
  .t .chip>span{display:inline-block;font-size:.78em;line-height:1;
    padding:.3em .6em .16em;border:1px solid currentColor;border-radius:999px}
  @supports (text-box:trim-both cap alphabetic){
    .t .chip>span{text-box:trim-both cap alphabetic;padding:.38em .6em}
  }
  .t a{color:inherit;text-decoration:none}
  .t a::after{content:"\\2009\\2197"}
  /* Five copies of every word, stacked. Only the top one takes a selection, so
     a drag across two blocks copies the text once and not five times. */
  .t>:not(.core){-webkit-user-select:none;user-select:none}
  /* The slab's own pixels are thrown away — the filter keeps nothing but its
     alpha and returns the silhouette. Hence the flat black: it is never seen. */
  .t .slab{color:#000;filter:var(--slabF)}
  .t .bloom{color:var(--bloom);filter:blur(var(--bloomR));opacity:1}
  .t .tight{color:transparent;
    text-shadow:0 0 calc(var(--glowR) * .35) var(--glow), 0 0 var(--glowR) var(--glow)}
  .t .ink{filter:blur(var(--soft))}
  .t .core{color:var(--ink);opacity:var(--solid)}
  /* text-shadow does nothing to an SVG, so the mark's tight glow is a pair of
     drop-shadows, and the layer needs a fill for them to have any alpha to cast. */
  .t-logo{line-height:0}
  .t-logo svg{height:var(--fs);width:auto;display:block;overflow:visible}
  .t-logo .slab svg{fill:#000}
  /* The filters sit on the layer's div, not on the <svg>: WebKit repaints only an
     <svg> root's own box and leaves the blur that reaches past it as a square edge.
     (The div already blurs once, so the old svg blur is folded in as x1.414.) */
  .t-logo .bloom svg{fill:var(--bloom)}
  .t-logo .bloom{filter:blur(calc(var(--bloomR) * 1.414))}
  .t-logo .tight svg{fill:var(--glow)}
  .t-logo .tight{filter:drop-shadow(0 0 calc(var(--glowR) * .35) var(--glow)) drop-shadow(0 0 var(--glowR) var(--glow))}
  .t-logo .ink svg{fill:var(--ink)}
  .t-logo .ink{filter:blur(calc(var(--soft) * 1.414))}
  .t-logo .core{opacity:var(--solid)}
  .t-logo .core svg{fill:var(--ink)}'''


def layers(tag, role, html, **attrs):
    """The three copies. Only the ink layer is real text; the other two are
    decoration and are hidden from the accessibility tree and from find-in-page."""
    extra = ''.join(f' {k}="{v}"' for k, v in attrs.items())
    return (f'<div class="t t-{role}"{extra}>'
            + ''.join(f'<{tag} class="{name}"'
                      + ('' if name == 'ink' else ' aria-hidden="true"')
                      # a link is followed on the top copy; the rest stay out of
                      # the tab order, or every link would be five stops
                      + '>' + (html if name == 'core'
                               else html.replace('<a ', '<a tabindex="-1" '))
                      + f'</{tag}>' for name in LAYERS)
            + '</div>')


LOGO_RAW = '<svg class="logo" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 405.76 481.63">\n  <path d="M114.11,0c-.01.91-.03,1.82-.03,2.72,0,37.34,0,74.67,0,112.01v2.97c6.41.12,12.68.04,18.94.05,6.29.01,12.59,0,18.88,0h75.65c.48,1.69.54,16.63.07,18.88h-113.43c-.04.91-.1,1.59-.1,2.28,0,87.89.04,175.78-.04,263.67-.02,23.15,16.08,42.26,37.46,46.96,25.8,5.67,51.84-11.48,56.6-37.5.54-2.94.81-5.97.82-8.95.06-27.41.04-54.82.04-82.23,0-.83,0-1.67,0-2.46,1.58-.49,16.06-.6,18.88-.14,0,.77,0,1.58,0,2.4,0,23.35,0,46.71,0,70.06,0,3.36.05,6.71.03,10.07-.17,35.88-24.74,68.57-60.98,78.13-4.46,1.18-9,1.99-13.61,2.34-.62.05-1.22.24-1.83.36h-10.91c-.61-.13-1.21-.28-1.82-.37-3.31-.5-6.69-.73-9.93-1.51-29.56-7.15-49.69-25.01-60.17-53.56-3.07-8.37-4.45-17.12-4.44-26.08.02-81.92.01-163.84.01-245.76,0-5.1,0-10.21,0-15.31,0-.74,0-1.48,0-2.39-1.13,0-1.96,0-2.79,0-19.5,0-39,0-58.5-.01-.97,0-1.93-.18-2.9-.28,0-6.15,0-12.31,0-18.46,1.11-.04,2.23-.12,3.34-.12,19.43,0,38.86,0,58.3,0,.81,0,1.62-.05,2.55-.08V0h49.92Z"/>\n  <path d="M386.94,318.11h18.7c.02.82.07,1.63.07,2.44,0,22.79,0,45.59,0,68.38,0,3.71,0,7.41.03,11.12.14,15.77-4.25,30.26-12.81,43.39-12.91,19.8-31.09,32.16-54.36,36.34-44.59,8.01-85.72-21.09-94.67-63.86-1.16-5.53-1.79-11.13-1.79-16.83.06-72.99.06-145.99,0-218.98,0-7.54,1.11-14.89,3.14-22.1,8.34-29.59,32.37-52.06,62.5-58.02,46.12-9.13,87.41,21,96.33,63.01,1.09,5.14,1.69,10.31,1.68,15.59-.05,33.21-.03,66.42-.03,99.63,0,.83,0,1.66,0,2.76h-113.7v2.52c0,39.64-.02,79.29,0,118.93.01,23.78,17.12,43.73,40.68,47.16,25.4,3.7,48.35-13.27,53.23-37.36.66-3.26.95-6.65.95-9.99.07-27.13.04-54.26.04-81.38,0-.89,0-1.78,0-2.76ZM356.01,262.05c.04-.8.1-1.48.1-2.16.05-36.97.12-73.95.13-110.92,0-18.86-16.55-33.63-35.34-31.6-16.52,1.78-28.88,15.32-28.9,31.85-.05,36.98-.02,73.95,0,110.93,0,.61.08,1.22.13,1.9h63.89Z"/>\n</svg>'
LOGO = LOGO_RAW.replace('<path ', '<path vector-effect="non-scaling-stroke" ')
PP = [('Thin',100,'normal'),('ThinItalic',100,'italic'),('Light',300,'normal'),('LightItalic',300,'italic'),
      ('Book',350,'normal'),('BookItalic',350,'italic'),('Regular',400,'normal'),('Italic',400,'italic'),
      ('Medium',500,'normal'),('MediumItalic',500,'italic'),('SemiBold',600,'normal'),('SemiBolditalic',600,'italic'),
      ('Bold',700,'normal'),('BoldItalic',700,'italic')]

def font_src(name, inline):
    path = os.path.join(REPO, 'fonts', name + '.woff2')
    if inline:
        b = base64.b64encode(open(path, 'rb').read()).decode()
        return f"url(data:font/woff2;base64,{b}) format('woff2')"
    return f"url(fonts/{name}.woff2) format('woff2')"

def font_faces(inline):
    """PP only. Nothing is set in Apoc any more, so that face is not served;
    fonts/Apoc-Variable.woff2 is kept on disk but unused."""
    out = []
    for n, w, s in PP:
        out.append(f"@font-face{{font-family:'PP Neue Montreal';src:{font_src('PPNeueMontreal-'+n, inline)};font-weight:{w};font-style:{s};font-display:swap}}")
    return '\n  '.join(out)

HEAD = '''<title>te online lecture</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<!-- The hieroglyph face is only for the animals, and must not hold up the
     page: a plain stylesheet link blocks the first paint until it answers,
     and where Google is unreachable (mainland China) that is a timeout. As
     media=print it loads without blocking, and switches on when it lands. -->
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Egyptian+Hieroglyphs&display=swap" media="print" onload="this.media='all'">
<style>
  __FONTS__

  :root{
    --font-sans:"PP Neue Montreal",-apple-system,"Helvetica Neue",Arial,sans-serif;
    --ink:#101410; --ink-brown:#822D00; --ink-soft:rgba(16,20,16,.7);
    --cell:min(__CELL__, calc(66vw / __COLS__));
  }
  *{box-sizing:border-box}
  html,body{margin:0;min-height:100%}
  /* No page scrollbar: with one, the right column read as jammed against it.
     Every inner scroller already hides its own. */
  html::-webkit-scrollbar{display:none;width:0;height:0}
  /* Not set where ::-webkit-scrollbar exists: Safari lets scrollbar-width win
     over it on the root, and then ignores both. */
  @supports not selector(::-webkit-scrollbar){html{scrollbar-width:none}}
  body{min-height:100vh;background:rgb(var(--bg1));color:var(--ink);position:relative;font-family:var(--font-sans);}
  .bg{position:fixed;inset:0;z-index:-1;
    background:linear-gradient(180deg,rgb(var(--bg0)) 0%,rgb(var(--bg1)) 70%,rgb(var(--bg2)) 100%)}
  /* Over everything, including the spine and the type — it is the medium, not a
     property of any one layer. Constant cell size, so it never tracks a font. */
  /* ?scrollgrain lays the grain over the document instead of over the screen.
     The reasoning was that a fixed blend has its backdrop change on every frame
     of a scroll, while one travelling with the page does not -- but it measured
     WORSE, and the reason is the area: over the document the blended region is
     the whole 2200px of it rather than one viewport. Kept as a record of a road
     that does not go anywhere. The grain stays fixed. */
  body{position:relative}
  .grain.scroll{position:absolute;top:0;left:0;right:var(--tools,0);bottom:auto;
    height:100%}
  .grain{position:fixed;inset:0 var(--tools,0) 0 0;z-index:4;pointer-events:none;
    mix-blend-mode:overlay;opacity:__GRAINA__;
    background-size:__GRAINSIZE__ __GRAINSIZE__;background-image:__GRAINURL__}
  @media (min-resolution:1.5dppx){.grain{background-size:__GRAIN2__ __GRAIN2__}}
  @media (min-resolution:2.5dppx){.grain{background-size:__GRAIN3__ __GRAIN3__}}
  :root{--grid-img:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'><path d='M0 0H1M0 0V1' fill='none' stroke='%23cccccc' stroke-width='.05' stroke-dasharray='.14 .1'/></svg>")}
  .nogrid .grid{display:none}
  .nogrid main{background-image:none !important}
  .grid{position:absolute;inset:0;pointer-events:none;z-index:0;
    background-image:var(--grid-img);
    background-size:var(--cell) var(--cell);
    background-position:calc(50% + var(--cell) / 2)
      calc(var(--poster-h, 0px) + var(--main-top) + var(--pre, 0px));}
  main{position:relative;z-index:1;display:flex;flex-direction:column;align-items:center;
    padding:calc(var(--main-top) + var(--pre, 0px)) 0 calc(12vh + var(--post, 0px));
    margin-right:var(--tools,0)}
  /* --pre and --post are room the script lends above and below the spine, so
     an opened segment at either end can still be brought to the middle. */
  :root{--main-top:8vh}
  /* Three drawings in one place: the 9,300 elements that never change, then a
     layer for the animals and a layer for the photographs, which are the only
     things that do. Neither takes the pointer, so a hit test still lands on
     the cells in the base.

     The base is NOT given a layer of its own. It was, on the reasoning that a
     still drawing should be rasterised once -- but a texture the size of the
     whole spine, about 900x4400 device pixels, costs more to keep and to
     composite than redrawing it saves. Measured slower, so it is off. ?base
     puts it back. What the split was worth is that a photograph fading in no
     longer drags the drawing underneath it into the repaint. */
  .spine{width:calc(__COLS__ * var(--cell));height:auto;overflow:visible;display:block}
  .spine.anim,.spine.pics{position:absolute;left:0;top:0;pointer-events:none}
  .cells rect{stroke:var(--grid-line);stroke-width:.05;stroke-dasharray:.14 .1;shape-rendering:crispEdges}
  .glyphs{--gfs:1.57px;--gdy:0.41px}
  .glyphs text{font-family:Menlo,Consolas,"DejaVu Sans Mono",monospace;font-size:var(--gfs);text-anchor:middle;dominant-baseline:auto;transform:translateY(var(--gdy));pointer-events:none}
  .glyphs text.h{font-family:"Noto Sans Egyptian Hieroglyphs",sans-serif;font-size:1.5px;dominant-baseline:central;transform:none}
  /* The photo left the segment for a layer of its own, so it is lit by its
     own class now rather than by the segment's. Fading it there no longer
     touches the drawing underneath it. */
  /* Fading a clipped photograph re-rasterises it on every frame of the fade
     unless it has a layer to fade ON. With one, opacity is the compositor's
     job and the picture is drawn once. The layer is one segment's box, not
     the page. */
  .pic{opacity:0;transition:opacity var(--lec-out,.26s) ease;will-change:opacity}
  /* `on` is hover-or-open as the script sees it. Not the same as :hover —
     after a click glides the spine under a still cursor, nothing is hovered
     until the reader moves, and :hover cannot be told that. */
  .pic.on{opacity:1}
  .seg{cursor:pointer}
  __TYPEBASE__
  __TOOLSCSS__
  __TYPECSS__
  __LECCSS__
  __THEMECSS__
  :root{--pad:24px}
  /* --tools is the width the side panel takes when it is open, so the stage
     gives way and the right-hand corners stay visible. */
  .poster{position:fixed;inset:0 var(--tools,0) 0 0;z-index:3;pointer-events:none;padding:var(--pad)}
  /* Nothing in the corners changes after load, but a filtered element gets
     re-rasterised whenever anything forces it to, and two things force it
     every frame: the lens blending against what is under it, and the grain
     blending over that. A blended element has to be composited against its
     backdrop, and a backdrop that is not a layer of its own is redrawn to
     provide one. Giving each corner its own layer means the filter runs once
     and what it produced is pasted from then on. ?nocache takes it back off. */
  .poster>*{position:absolute;pointer-events:auto;width:max-content;margin:0;
    will-change:transform}
  .poster h1,.poster p{margin:0}
  /* Beside the spine a corner has only its own column: the measure is capped
     at the room between the page edge and the spine, never across it. */
  @media not all and (max-width:__NARROW__px){
    /* The spine in the middle of the page, everything written in the column
       left of it, and the lecture blocks in the room right of it. --spine-x
       is where the spine starts; the grid under it and the room beside it
       follow it. --col is the written column's measure: its own width, but
       never closer to the spine than 40px, so on a narrower screen the
       column gives way rather than the spine moving off centre. */
    :root{--spine-x:calc((100vw - var(--tools,0px) - __COLS__ * var(--cell)) / 2);
      --col:min(clamp(280px, 26vw, 380px), calc(var(--spine-x) - var(--pad) - 40px))}
    .poster{--col-fit:var(--col)}
    main{align-items:flex-start;margin-left:var(--spine-x)}
    .grid{background-position-x:var(--spine-x)}
    /* The right-hand corners share their side with the open lecture, which
       covers it top to bottom, so they step aside while one is open. A
       hovered block does not reach them and leaves them be. */
    /* Beside the spine's hints: the spine's at the foot of the screen under
       it, the written column's at the column's foot. */
    .cue.cue-click{display:flex;left:0;right:var(--tools,0px);bottom:18px}
    .cue.cue-col{display:flex;left:var(--pad);width:var(--col);bottom:0;padding:18px 0 14px}
    .lec .cue-lec{padding:18px 0 14px}
    /* No ground under a "see more" here: laid over a photograph or the
       page in a column, any patch of green read as a stain. Its own light
       carries it. */
    .cue-foot::before{display:none}
    .head-r,.foot-r{transition:opacity var(--lec-in,.24s) ease}
    body:has(.lec.open) :is(.head-r,.foot-r){opacity:0;pointer-events:none;transition-duration:var(--lec-off,0s)}
    /* The bottom-left column is longer than some screens are tall. It stays
       on the bottom margin while it fits; when it does not, it stops under the
       logo and scrolls on its own. The first child's auto margin is what does
       both -- it takes the slack when there is some and is zero when there is
       none, so the top is never scrolled out of reach. The box is padded by
       the glow's reach, or the scroller would clip the light off the edges,
       and that padding fades, so a line scrolled up under the logo goes soft
       rather than being cut -- but nothing at rest sits in the fade. */
    .poster>.foot{--halo:26px;
      top:calc(var(--pad) + __MARKFS__ + 80px - var(--halo));
      bottom:calc(var(--pad) - var(--halo));left:calc(var(--pad) - var(--halo));
      padding:var(--halo);overflow-y:auto;scrollbar-width:none;
      -webkit-mask-image:linear-gradient(to bottom,transparent,#000 var(--halo));
      mask-image:linear-gradient(to bottom,transparent,#000 var(--halo))}
    .poster>.foot::-webkit-scrollbar{display:none}
    .poster>.foot>:first-child{margin-top:auto}
  }
  /* Pinned to the right, but read from the left. */
  .poster>.foot-r{align-items:flex-start;text-align:left}
  /* Four corners. Everything on the poster is pinned to one of them, so a new
     block is a class, not a new rule. The right-hand pair is set right-aligned:
     they grow inward, away from their edge. */
  .poster>*{display:flex;flex-direction:column}
  .head,.foot{left:var(--pad);align-items:flex-start;text-align:left}
  .head-r,.foot-r{right:var(--pad);align-items:flex-end;text-align:right}
  .head,.head-r{top:var(--pad)}
  .foot,.foot-r{bottom:var(--pad)}
  /* A role that follows a sibling in the same corner sets its own space above,
     and so does one inside a box -- the first one too, since the box itself
     has no gap to give. */
  .poster>*>*+*{margin-top:var(--gap,0)}
  .poster .info{display:flex;flex-direction:column;align-items:flex-start}
  .poster .info>*,.poster .role-link>*{margin-top:var(--gap,0)}
  /* several roles as one link (see `href` in ROLES): laid out as they would
     be without it */
  .poster .role-link{display:flex;flex-direction:column;align-items:flex-start;
    color:inherit;text-decoration:none}
  .poster .role-link>:first-child{margin-top:0}
  .poster .role-link:focus-visible{outline:2px solid var(--a-ink);outline-offset:6px}
  /* Sign up, top right: set as a lecture's is, the words underlined and the
     arrow after them not (an inline-block is not given its parent's line) */
  .head-r .role-link{position:relative}
  .head-r .role-link+.role-link{z-index:2}   /* the link under Sign up sits over it */
  .head-r .role-link+.role-link{margin-top:8px}
  .head-r .t-joinzh{--ls:.01em}
  .head-r .t>*{width:max-content}
  @media (max-width:760px){.head-r .role-link+.role-link{margin-top:10px}}
  .t-join>*,.t-joinzh>*{text-decoration:underline;text-decoration-thickness:1px;
    text-underline-offset:.18em}
  .t-join>*::after,.t-joinzh>*::after{content:"\\2197";display:inline-block;margin-left:.12em}
  /* The reading -- the information's paragraphs and a lecture's description
     and bios -- a touch more open than the ramp gives its size. */
  .poster :is(.t-desc,.t-facts),.lec :is(.t-lecb,.t-lecbio){--lh:1.06}
  /* The hints (cues()). Each width shows its own, below; they stay up, and a
     "see more" goes only while there is no more (.end). In green on a wider
     pale light than the text's. */
  .cue{display:none;justify-content:center;text-align:center;position:fixed;z-index:3;
    pointer-events:none;transition:opacity .3s ease}
  .cue.end{opacity:0}
  .nocues .cue{display:none !important}   /* ?nocues, ?clean */
  .clean .role-link:has(.t-joinzh),.clean .t-joinzh{display:none !important}   /* ?clean */
  .hidecursor .lens{display:none !important}   /* ?hidecursor: hide the X-ray circle (combine: ?clean&hidecursor) */
  .hidenumbers .t-lecno{display:none !important}   /* ?hidenumbers: the 01-08 on the spine */
  .onlyspine .poster,.onlyspine .themes,.onlyspine .view,.onlyspine .cue,.onlyspine .lecs,.onlyspine .t-lecno{display:none !important}   /* ?onlyspine: the spine and nothing else */
  /* ...and no room kept under it for the information panel (narrow screens) */
  html.onlyspine{--info-panel:0px;--panel:0px;--panel-fade:0px;--post:0px}
  html.onlyspine main{padding-bottom:0}
  /* ...and it keeps one size at every width (the design size); ?cell=<px> still overrides */
  html.onlyspine{--cell:9px}
  html.onlyspine main::before,html.onlyspine main::after{display:none}   /* no fade at the top or foot */
  .cue .t-cue{--glowR:3.4em;--bloomR:10px}
  /* over the spine, on a soft patch of the ground so they read there */
  .cue-soft::before{content:"";position:absolute;z-index:-1;left:50%;top:50%;
    width:220px;height:64px;transform:translate(-50%,-50%);
    background:radial-gradient(closest-side,rgb(var(--bg-p0) / .85),rgb(var(--bg-p0) / 0))}
  /* at the foot of what scrolls, on a touch of ground */
  .cue-foot::before{content:"";position:absolute;inset:0;z-index:-1;
    background:linear-gradient(rgb(var(--bg-p1) / 0),rgb(var(--bg-p1) / .9) 75%)}
  .lec .cue-lec{position:absolute;left:0;right:0;bottom:0}
  .lec.open .cue-lec{display:flex;z-index:6}
  /* A block stays in the corner it was placed in at every width. The measures
     are in ch and capped against --fit, which is what keeps the two bottom
     corners from meeting. */
  /* A phone. Three columns will not fit at any size, so the poster stops being
     a poster laid over the page and becomes the top of it: the corners come
     down out of their fixed positions and are read first, top to bottom, and
     the spine follows, as wide as the margins allow.

     --poster-h is where the spine starts now, which the grid has to know to
     stay on the cells. */
  @media (max-width:__NARROW__px){
    :root{--pad:16px;--cell:calc((100vw - 2 * var(--pad)) * .72 / __COLS__)}
    .poster{position:relative;inset:auto;z-index:2;pointer-events:auto;
      display:flex;flex-direction:column}
    .poster>*{position:relative;left:auto;right:auto;top:auto;bottom:auto;
      width:auto;will-change:auto}
    /* The panel at the foot of the screen: the information, or an open
       lecture in its place. Its ground is not the panel's own: it is laid
       once, behind whichever of the two is up, and fades out ABOVE the panel.
       The words fade separately, inside the panel, so a line scrolled up has
       gone before it reaches the part of the ground the spine shows through
       -- when the two faded together, the last line and the spine overlapped.
       The top of the screen gets the same, smaller, so the spine does not
       meet the edge in a hard line. Both sit over the spine and under the
       head and the panel's words (main is below the poster; an open lecture
       is lifted over them inside main). */
    /* Two heights: the information's panel, and an open lecture's. --panel
       is whichever is up, so the ground behind it follows. An open lecture's
       is 404px on a phone as tall as the ones it was tuned on (about 812),
       and a like share of the screen on a shorter one, so the spine keeps
       its room above it. */
    :root{--info-panel:200px;--lec-panel:calc(min(440px, 54svh) - 36px);--panel:var(--info-panel);
      --halo:26px;--panel-fade:26px}
    body:has(.lec.open){--panel:var(--lec-panel)}
    /* the room under the last thing is the panel that is up -- the information,
       or an open lecture, which is taller -- so the last row can be scrolled
       clear of it */
    main{padding-bottom:calc(var(--panel) + 24px + var(--post, 0px))}
    main::before,main::after{content:"";position:fixed;left:0;right:0;z-index:2;
      pointer-events:none}
    main::before{top:0;height:64px;background:linear-gradient(rgb(var(--bg0)),rgb(var(--bg0) / 0))}
    main::after{bottom:0;height:calc(var(--panel) + var(--panel-fade));
      background:linear-gradient(rgb(var(--bg-p0) / 0),rgb(var(--bg-p0)) var(--panel-fade),rgb(var(--bg2)))}
    /* The top: the logo on the left, the title over the subtitle in the
       middle of the page, each on one line. Two equal outer columns are what
       keep the middle one centred on the page rather than on what is left
       beside the logo. The foot corner dissolves (display:contents) so its
       title and subtitle take the middle column and its info box leaves for
       the panel. The logo spans both rows and is taller than the two lines
       together; the second row takes what is left over, or the grid shares
       it out and the subtitle drifts away from the title. */
    .poster{display:grid;grid-template-columns:1fr auto 1fr;grid-template-rows:auto 1fr;
      column-gap:12px;align-items:start}
    /* It stays at the top while the spine scrolls under it, with no ground of
       its own: the spine runs on up to the top of the screen. Only the pieces take the pointer,
       so a tap in the gap still lands on the spine. */
    .poster{position:fixed;top:0;left:0;right:0;pointer-events:none;padding-bottom:0}
    .poster>*,.poster .info{pointer-events:auto}
    .poster>.head{grid-row:1 / span 2}
    .t-logo{--fs:56px}
    .poster>.foot{display:contents}
    /* The phone's hints. The spine's sits up on its tail, where a thumb would
       go to scroll it -- not down at the panel, which a thumb there would
       scroll instead -- over whichever panel is up. The information's is at
       that panel's foot, and stands aside while a lecture's is up. */
    .cue-tap{display:flex;left:0;right:0;bottom:calc(var(--info-panel) + 40px)}
    body:has(.lec.open) .cue-tap{bottom:calc(var(--lec-panel) + 16px)}
    .cue-more{display:flex;left:0;right:0;bottom:0;padding:14px 0 8px}
    body:has(.lec.open) .cue-more{opacity:0}
    .lec .cue-lec{padding:14px 0 8px}
    /* the series' Sign up in the top right, level with the logo */
    .poster>.head-r{grid-column:3;grid-row:1;justify-self:end}
    .foot-r{display:none}
    /* A line scrolled up fades over --info-fade; the first line sits
       --info-lead under the top of the solid ground. The fade is the longer,
       so the box reaches up past the solid ground by the difference, and
       there the words' fade and the ground's overlap a little -- traded for
       a smaller gap between the spine and the first line (the ground's fade
       plus the lead). */
    .poster .info{--info-fade:26px;--info-lead:0px;
      position:fixed;left:0;right:0;bottom:0;
      height:calc(var(--info-panel) + var(--info-fade) - var(--info-lead));
      padding:var(--info-fade) var(--pad) var(--pad);overflow-y:auto;scrollbar-width:none;
      -webkit-mask-image:linear-gradient(to bottom,transparent,#000 var(--info-fade));
      mask-image:linear-gradient(to bottom,transparent,#000 var(--info-fade))}
    .poster .info::-webkit-scrollbar{display:none}
    .poster .info>:first-child{margin-top:0}
    .poster .info>.t,.poster .role-link>.t{--maxw:100%}
    /* tighter on a phone: te editions to the title, the subtitle to Intro */
    .poster .t-title{--gap:4px}
    .poster .t-desc{--gap:20px}
    body:has(.lec.open) .poster .info{visibility:hidden}
    /* The page itself does not scroll on a phone: the spine scrolls in main,
       which covers the screen, and the panel scrolls on its own beside it.
       When the page scrolled, the browser's bars came and went with it and
       the screen changed height under the panel; and with the panel's
       scroller inside the page's, a swipe on the panel just after a swipe on
       the spine was often taken as more of the page. Two scrollers side by
       side leave nothing to decide: a finger scrolls what it is on.

       The grid goes with the spine, so it is drawn on main and scrolls with
       its content (background-attachment:local). The spine starts level with
       the middle of the logo, beside it. */
    :root{--main-top:-32px}
    /* Nothing left over to scroll, either. body's min-height is 100vh, and
       on iOS 100vh is the screen with the bars away -- taller than the page
       with them showing, so the page could still be dragged up by the
       difference, taking the head off the top with it. Hence the head is
       fixed, too, rather than sticky: it no longer rides on the page at all. */
    html,body{height:100%;min-height:0;overflow:hidden;overscroll-behavior:none}
    .grid{display:none}
    main{position:fixed;inset:0;margin:0;overflow-y:auto;overscroll-behavior:contain;
      scrollbar-width:none;
      padding-top:calc(var(--poster-h, 0px) + var(--main-top) + var(--pre, 0px));
      background-image:var(--grid-img);background-size:var(--cell) var(--cell);
      background-attachment:local;
      background-position:calc(50% + var(--cell) / 2)
        calc(var(--poster-h, 0px) + var(--main-top) + var(--pre, 0px))}
    main::-webkit-scrollbar{display:none}
    .poster .info{overscroll-behavior:contain}
  }
  @media (max-width:__MID__px){
    __TYPECSS_SMALL__
  }
  /* The lens is read against the spine, so it shrinks with it, on the same
     slide and by the same share -- the feather too, or a smaller lens would
     come out softer. ?lens and ?feather still override both. */
  .lens{--lens:__LENS__;--feather:__FEATHER__}
  .lens{position:fixed;left:0;top:0;width:var(--lens,100px);height:var(--lens,100px);border-radius:50%;--lens-rgb:138 138 138;background:rgb(var(--lens-rgb));filter:blur(var(--feather,8px));
    mix-blend-mode:difference;pointer-events:none;z-index:100;transform:translate(-1000px,-1000px);will-change:transform;display:none}
  @media (hover:hover) and (pointer:fine){.lens{display:block}}
  /* The lens goes by the pointer, not the width: a narrowed desktop window keeps it,
     a touch screen never has it (the script removes it there; see the lens switches). */
  /* ?bakedlens draws the same Gaussian into an image once instead of running
     the filter on every frame. It is cheaper -- a blend cannot be cached and
     the filter widens the patch of backdrop it has to read -- but the live
     filter is the one that looks right, so it is the one that ships. */
  .lens.baked{filter:none;border-radius:0;background:none no-repeat center/100% 100%;
    background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'><path d='M0 0H1M0 0V1' fill='none' stroke='%23cccccc' stroke-width='.05' stroke-dasharray='.14 .1'/></svg>");
    width:calc(var(--lens,100px) + 6 * var(--feather,8px));
    height:calc(var(--lens,100px) + 6 * var(--feather,8px))}
    width:calc(var(--lens,100px) + 6 * var(--feather,8px));
    height:calc(var(--lens,100px) + 6 * var(--feather,8px));
    background:radial-gradient(circle closest-side,rgb(var(--lens-rgb) / 1.000) 0%,rgb(var(--lens-rgb) / 1.000) 10%,rgb(var(--lens-rgb) / 1.000) 20%,rgb(var(--lens-rgb) / 1.000) 30%,rgb(var(--lens-rgb) / 0.995) 40%,rgb(var(--lens-rgb) / 0.948) 50%,rgb(var(--lens-rgb) / 0.758) 60%,rgb(var(--lens-rgb) / 0.411) 70%,rgb(var(--lens-rgb) / 0.125) 80%,rgb(var(--lens-rgb) / 0.019) 90%,rgb(var(--lens-rgb) / 0.001) 100%)}

</style>'''

LEC_CSS = '''.peek-flood{flood-color:var(--peek-green,#80C58A)}
  /* The lecture blocks. One per segment of the spine, parked at the middle of
     its own segment and laid alongside it. Nothing about them is in the spine:
     the block is placed by a fraction of the spine\'s height, so it follows the
     spine through every size it takes.

     WHEN THEY ARE SEEN IS ALL IN ONE PLACE — the `.lec.on` rule. A block is
     `on` while its segment is hovered or open, and nothing else turns it on:
     a state the reader cannot see the cause of is a state they cannot dismiss. */
  .stage{position:relative;width:calc(__COLS__ * var(--cell))}
  /* in: how fast a block arrives. out: how fast the photo under it leaves.
     The type does not leave — it cuts, so releasing a segment gives the poster
     straight back rather than holding a fading ghost of the last one. */
  :root{--lec-in:.24s; --lec-out:.26s; --lec-off:0s}
  .lecs{position:absolute;inset:0;pointer-events:none;
    /* room the spine leaves on one side, which is what a block has to live in */
    --side:calc(100vw - var(--tools,0px) - __COLS__ * var(--cell)
      - var(--spine-x, calc((100vw - var(--tools,0px) - __COLS__ * var(--cell)) / 2)));
    --lec-gap:48px}       /* between the spine and the block, at most */
  /* A block's own measures, wherever it is housed (see .sheet). */
  .lecs,.sheet{
    --lec-rise:10px;      /* how far a block travels as it arrives */
    --lec-under:28px;     /* Sign Up to the description, in an open block */
    --lec-top-open:36px;  /* the top of the screen to an open block's first line */
    --lec-lead:8px;
    --lec-halo:26px}   /* how far the type's glow reaches past its box */
  /* On a phone the blocks leave the spine for here: an open one is a panel
     that scrolls, and inside main it would be a scroller inside the spine's,
     so a swipe on it was taken as the spine's. Side by side, it is not. */
  .sheet{position:relative;z-index:3;
    /* as in .lecs: the unseen blocks take nothing; .lec.open takes it back */
    pointer-events:none}
  /* Every block starts on the same vertical line. That line is the widest the
     spine ever gets, not the width of this segment, so a narrow vertebra does
     not pull its block inboard of the others and the eight left edges stack. */
  /* The head straddles the segment's centre of mass, so three lines of type sit
     level with the middle of the shape they name. .more is taken out of the
     flow below it, which is what keeps the head still while the detail opens:
     the block's own height is the head's height and nothing else. */
  /* Three columns: the written one, the spine, the lectures. The lectures'
     column is the written one's mirror -- the same measure, --col, set in
     from the right edge by the same --pad the written one is set in from the
     left -- so the two sides of the spine are the same width. */
  .lec{position:absolute;left:100%;
    --lec-w:var(--col, calc(var(--side) - 2 * var(--pad)));
    margin-left:calc(var(--side) - var(--pad) - var(--lec-w));
    top:calc(var(--y) * 100%);
    width:var(--lec-w);
    opacity:0;transform:translateY(calc(-50% + var(--lec-rise)));
    transition:opacity var(--lec-off), transform var(--lec-off);
    will-change:opacity,transform;
    /* Seven of these eight are always invisible, and opacity:0 does not stop
       a thing being rendered -- it is rasterised in full and then composited
       at zero. Which meant the page drew every word of all eight blurbs,
       five times over, three of those blurred, to show one of them. */
    content-visibility:hidden}
  /* The detail is the click's half of the bargain. It is laid out either way,
     so opening one does not reflow the block around it -- only its height and
     its ink change, and the block stays centred on its own segment throughout. */
  /* The detail is back in the flow, so the block's height is head plus detail
     and translateY(-50%) keeps the WHOLE thing level with the segment however
     much of it is showing.

     Which rules out the usual 0fr -> 1fr reveal: overflow's clip box and the
     box that height is measured from are the same box, so the room the glow
     needs is room the layout would count too (and padding on a clipped box
     cannot collapse to zero at all). clip-path is the way out -- it takes
     negative insets, so it reaches past the box on three sides and never
     touches a letter, while only the bottom edge sweeps down as it opens.
     --more-h is the detail's natural height, measured once the fonts land. */
  /* A closed detail is height:0 with its whole text overflowing it, and
     overflow counts toward how far the page scrolls. So a hover near the end
     of the page lengthened the page, the leave shortened it, and at the
     bottom the browser pulled the scroll back up each time: the spine rose
     and fell under the pointer. Closed, it is clipped -- but not its glow. */
  .lec:not(.open) .more{overflow:clip;overflow-clip-margin:var(--lec-halo)}
  .lec .more{height:0;opacity:0;
    clip-path:inset(calc(-1 * var(--lec-halo)) calc(-1 * var(--lec-halo)) 0);
    transition:height var(--lec-off), opacity var(--lec-off),
               clip-path var(--lec-off)}
  .lec.open .more{height:var(--more-h, auto);opacity:1;
    clip-path:inset(calc(-1 * var(--lec-halo)));
    transition-duration:var(--lec-in),var(--lec-in),var(--lec-in)}
  /* --lec-lead is the block's own rhythm; a role's --gap is what the panel adds
     on top of it, the same knob that spaces the roles in the corners. The
     detail's first line takes only its gap: its distance from the title above
     is already .more's lead. */
  .lec .more-in>*+*,.lec .scroll>*+*{margin-top:calc(var(--lec-lead) + var(--gap,0px))}
  .lec .more-in>:first-child,.lec .scroll>:first-child{margin-top:var(--gap,0px)}
  /* Each line's glow spills onto the line under it, and in document order the
     one underneath paints last and washes over the one above. Reversed: the
     first line keeps its edges and every glow falls behind what came before.
     .more carries a clip-path, so it is its own stacking context and the two
     inside it order among themselves. */
  .lec>*,.lec .more-in>*,.lec .scroll>*{position:relative}
  .lec .scroll>:nth-child(1){z-index:9}
  .lec .scroll>:nth-child(2){z-index:8}
  .lec .scroll>:nth-child(3){z-index:7}
  .lec .scroll>:nth-child(4){z-index:6}
  .lec .scroll>:nth-child(5){z-index:5}
  .lec>:nth-child(1){z-index:4}
  .lec>:nth-child(2){z-index:3}
  .lec>:nth-child(3){z-index:2}
  .lec>:nth-child(4){z-index:1}
  .lec .more-in>:nth-child(1){z-index:3}
  .lec .more-in>:nth-child(2){z-index:2}
  .lec .more-in>:nth-child(3){z-index:1}
  .lec>*+*{margin-top:calc(var(--lec-lead) + var(--gap,0px))}
  /* The numbers sit on the spine itself, dead centre of each segment, so a
     number and the photo it belongs to arrive in the same place. They are
     always up: they say there are eight of these before anything is hovered. */
  .t-lecno{position:absolute;left:calc(var(--nx) * 100%);
    top:calc(var(--ny) * 100%);transform:translate(-50%, -50%);
    opacity:.8;transition:opacity var(--lec-off)}
  .t-lecno.on{opacity:1;transition:opacity var(--lec-in) ease}
  /* The lecture's pictures: one above the other, each the full measure and
     its own shape. */
  .lec .lec-pics{display:grid;gap:8px;margin-top:calc(var(--lec-lead) + 14px)}
  .lec .lec-pics img{width:100%;height:auto;display:block}
  .lec .lec-fig{margin:0}
  .lec .lec-fig>.t,.lec .lec-pics-cap>.t{margin-top:6px}
  .lec .lec-pics-cap{margin-top:0}
  /* The recording: 16:9, the poster frame cropped to it (hqdefault carries
     black bars), a plain play mark over it. Once played the iframe has the box. */
  .lec .lec-replay{margin-top:calc(var(--lec-lead) + 14px);margin-bottom:calc(var(--lec-lead) + 14px)}
  .lec .lec-replay>.t{margin-bottom:8px}
  .rp,.lec-replay iframe{display:block;width:100%;aspect-ratio:16/9;height:auto;
    border:0;background:#000}
  .rp{position:relative;padding:0;overflow:hidden;cursor:pointer;color:inherit}
  .rp img{width:100%;height:100%;object-fit:cover;display:block}
  .rp-play{position:absolute;left:50%;top:50%;width:56px;height:56px;margin:-28px 0 0 -28px;
    border-radius:50%;background:rgba(0,0,0,.55);transition:background .2s}
  .rp-play::after{content:"";position:absolute;left:22px;top:17px;border-style:solid;
    border-width:11px 0 11px 18px;border-color:transparent transparent transparent #fff}
  .rp:hover .rp-play,.rp:focus-visible .rp-play{background:rgba(0,0,0,.8)}
  .rp:focus-visible{outline:2px solid var(--a-ink);outline-offset:3px}
  /* A speaker: the bio, then the portrait under it, uncropped. */
  .lec .lec-sp{margin-top:calc(var(--lec-lead) + 14px)}
  .lec .lec-sp .face{width:50%;height:auto;display:block;margin-top:12px}
  .lec .t{max-width:100%}
  .lec .t>*{max-width:100%}
  .lec.on{content-visibility:visible;opacity:1;transform:translateY(-50%);
    transition-duration:var(--lec-in),var(--lec-in)}
  /* An open block is something to read, copy from and click through, so it
     takes the pointer. A hovered one does not: it goes the moment the pointer
     leaves its segment, and it would only ever be caught half way. */
  .lec.open{pointer-events:auto}
  /* A link, not a button: the words underlined, the arrow after them not. */
  .lec .signup{display:block;width:max-content;color:inherit;text-decoration:none}
  .lec .signup .u{text-decoration:underline;text-decoration-thickness:1px;
    text-underline-offset:.18em}
  .lec .signup.gone{display:none}
  .lec .signup:focus-visible{outline:2px solid var(--a-ink);outline-offset:3px}
  /* Once the column narrows, an open block's detail runs long enough to reach
     its neighbours, and a hovered neighbour lands on it. Whichever it lands
     on, the hovered one is on top: it is the one just asked for. Left to
     document order, a hover above the open block went under it. Beside the
     spine only -- on a phone the block is a sheet with its own place. */
  @media not all and (max-width:__NARROW__px){
    .lec.open{z-index:1}
    .lec.on:not(.open){z-index:2}
    /* An open block is pinned to the screen and takes its whole height: the
       head, the language and Sign Up at the top, level with the logo, and
       under them the rest, which scrolls on its own down to the foot of the
       screen. A scroll that reaches its end stops there rather than carrying
       on into the page, so the spine scrolls under a block that stays, and the
       block scrolls without moving the spine. --lecs-r is where .lecs ends on
       the screen, set by the script: fixed, the block no longer has .lecs to
       hang off. */
    .lec.open{position:fixed;left:var(--lecs-r,100%);top:0;height:100vh;
      padding-top:var(--lec-top-open);box-sizing:border-box;transform:none;
      display:flex;flex-direction:column;
      /* No transitions: the move from the segment to here is the script's
         (arrive()), which knows where the head was. */
      transition:none}
    .lec.open .more{transition:none}
    .lec.open>*{flex-shrink:0}
    /* The detail takes what is left of the screen, so nothing is measured
       here: --more-h is the beside-the-spine reveal's number, not this one's. */
    .lec.open .more{height:auto;flex:1 1 0;min-height:0;display:flex;flex-direction:column}
    .lec.open .more-in{flex:1 1 0;min-height:0;display:flex;flex-direction:column}
    .lec.open .more-in>:not(.scroll){flex-shrink:0}
    /* While another segment is hovered, that one's head is laid over the open
       block on a ground of the page's own green, drawn to the outline of the
       type and its glow (#peek-ground). Leaving the segment takes it away with
       the head. */
    html.peek .lec.on:not(.open){filter:url(#peek-ground)}
    /* The glow needs room at the scroller's sides, so the box reaches out by
       the halo and the padding takes it back. At the top it cannot: that room
       is Sign Up's, and text scrolled into it would run behind it. There the
       edge fades instead, once there is something scrolled up past it (.up,
       set by the script). The foot is the screen's own edge. */
    .lec.open .scroll{flex:1 1 0;min-height:0;overflow-y:auto;overscroll-behavior:contain;
      scrollbar-width:none;--ft:0px;
      margin-left:calc(-1 * var(--lec-halo));margin-right:calc(-1 * var(--lec-halo));
      padding:var(--lec-halo) var(--lec-halo) var(--pad);
      /* the first line's glow needs the halo above it too: the box starts
         that much higher, in the space under Sign Up, and the padding puts the
         words back --lec-under below it */
      margin-top:calc(var(--lec-under) - var(--lec-halo));
      -webkit-mask-image:linear-gradient(transparent,#000 var(--ft));
      mask-image:linear-gradient(transparent,#000 var(--ft))}
    .lec.open .scroll.up{--ft:var(--lec-halo)}
    .lec.open .scroll::-webkit-scrollbar{display:none}
    /* level with the date: its top is the block's first line's */
    .lec.open .lec-close{display:block;position:absolute;top:calc(var(--lec-top-open) - 2px);right:0;z-index:5;
      margin:0;padding:0 2px;border:0;background:none;cursor:pointer;line-height:0}
    .lec-close .t-lecx{--fs:__CLOSEFS__;--lh:.5;--w:300}   /* narrows with the type */
  }
  /* The phone's close button; beside the spine a click elsewhere does it. */
  .lec-close{display:none}
  /* On a phone the open lecture takes the panel at the foot of the screen, the
     one the information sits in the rest of the time. Sign up and the close
     are a bar across its top that stays put; everything else -- when, who,
     the title, the language, the description -- scrolls under it. The script
     moves the pieces into .lec-bar and .lec-body while the screen is narrow
     (and back when it is not); .more and its inner box step out of the way
     (display:contents) so what is inside them stacks in the body. */
  @media (max-width:__NARROW__px){
    /* --lec-top is the room between the top of the solid ground and the bar.
       The panel itself is not masked: the bar's glow would be faded with it,
       which is what made the close look off centre. Only the body fades. */
    .lec{--lec-top:6px;
      position:fixed;left:0;right:0;top:auto;bottom:0;width:auto;
      height:calc(var(--lec-panel) + var(--halo) - var(--lec-top));margin:0;
      padding:var(--halo) 0 0;overflow:hidden;
      /* no pointer-events here: all eight panels are stacked on the screen,
         seven of them unseen, and only the open one (.lec.open, above) may
         take a tap -- the rest would swallow every tap on the spine behind */
      display:flex;flex-direction:column}
    /* The panel changes in one frame. It used to rise and fade in, but the
       one it replaced -- the information, or the last lecture -- went at once,
       so every tap left the panel's ground empty for a quarter of a second:
       a flash between the two. */
    .lec,.lec.on{transform:none;transition:none}
    /* over the segment numbers, which come later in the page and would
       otherwise show through */
    .lec.open{z-index:3}
    /* Sign up on the left, the close on the right */
    .lec-bar{flex:none;position:relative;z-index:2;display:flex;justify-content:space-between;
      align-items:center;column-gap:16px;padding:0 var(--pad)}
    .lec-bar>*{margin:0}
    /* the code field, when open, is a row of its own under Sign up and the close */
    .lec-bar{flex-wrap:wrap}
    .lec .lec-bar>.lec-room{order:3;flex:0 0 100%;margin-top:10px}
    /* It starts right under the bar, never under it: a line scrolled up
       fades out over --under, the room above the first line, before it
       reaches Sign up. */
    .lec-body{--under:16px;flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;
      scrollbar-width:none;padding:var(--under) var(--pad) var(--pad);
      -webkit-mask-image:linear-gradient(transparent,#000 var(--under));
      mask-image:linear-gradient(transparent,#000 var(--under))}
    .lec-body::-webkit-scrollbar{display:none}
    .lec .more,.lec .more-in{display:contents}
    .lec-body>*+*,.lec .more-in>*+*{margin-top:calc(var(--lec-lead) + var(--gap,0px))}
    /* the language chip stands apart: 12px under the title, and 6px more
       than the date-to-speaker gap over the description */
    .lec .more-in>.t-lecl{margin-top:12px}
    .lec .more-in>.scroll{margin-top:calc(var(--lec-lead) + __WHOGAP__px + 6px)}
    .lec .more-in>.scroll>:first-child{margin-top:0}
    .lec-close{display:block;padding:0 2px;border:0;background:none;cursor:pointer;
      line-height:0}
    .lec-close .t-lecx{--fs:24px;--lh:1;--w:300;--slabF:url(#bl-t20-s)}
  }'''


BODY = '''
<script>
  // A reload starts the poster from its top, spine and all, rather than the
  // browser putting the page back where it was scrolled to.
  if('scrollRestoration' in history)history.scrollRestoration='manual';
  scrollTo(0,0);
</script>
__THEMEPICK__
__BACKLIGHT__
<div class="bg"></div>
<div class="grid"></div>
<div class="lens" id="lens"></div>
<div class="poster">
__CORNERS__
</div>
<div class="grain"></div>
<div class="sheet"></div>
__VIEW__
__CUES__
<main id="content">
<div class="stage">
__SPINE__
__SCHED__
<div class="lecs">
__LECS__
</div>
</div>
<script>
  // The links under Sign up are set to Sign up's width, and their size follows
  // from that: every length on them is in em, so the width is linear in the
  // size and one measure at a trial size is enough.
  (function(){
    const fit=()=>{
      const a=document.querySelector('.t-join .ink');
      if(!a)return;
      ['joinzh'].forEach(r=>{
        const b=document.querySelector('.t-'+r+' .ink');if(!b)return;
        const t=b.closest('.t');t.style.setProperty('--fs','10px');
        const wa=a.getBoundingClientRect().width,wb=b.getBoundingClientRect().width;
        if(wa&&wb)t.style.setProperty('--fs',(10*wa/wb)+'px');});};
    fit();addEventListener('resize',fit);
    if(document.fonts&&document.fonts.ready)document.fonts.ready.then(fit);
  })();
</script>
<script>
  // A segment has two states and its lecture block reads both: hovered, and
  // open (clicked, and it stays open until something else is). The script only
  // ever sets the classes; when a class is worth seeing is CSS.
  (function(){
    const segs=[...document.querySelectorAll('.seg')];
    const lecs=segs.map((g,i)=>document.querySelector('.lec[data-lec="'+i+'"]'));
    const nos=segs.map((g,i)=>document.querySelector('.t-lecno[data-lec="'+i+'"]'));
    // the photo moved to a layer of its own, so it is lit directly
    const pics=segs.map((g,i)=>document.querySelector('.pics .pic[data-seg="'+i+'"]'));
    // A collapsed .more is height:0 with its content overflowing, so the inner
    // box still lays out at full size and can be measured where it stands.
    // Measured at the moment of opening, which is the only moment the number is
    // needed and the only one certain to be current: the height moves for the
    // font swap, for a reflow, and for every drag of a spacing slider in the
    // panel, and a stale one shears the bottom off the detail. (A
    // ResizeObserver does not help here -- .more is height:0 with the box
    // overflowing it, and that box's changes are not reported.)
    const mores=[...document.querySelectorAll('.lec .more')];
    const note=m=>{const h=m&&m.firstElementChild.offsetHeight;
      if(h)m.style.setProperty('--more-h',h+'px');};
    const noteAll=()=>mores.forEach(note);
    noteAll();
    if(document.fonts&&document.fonts.ready)document.fonts.ready.then(noteAll);
    addEventListener('resize',noteAll,{passive:true});
    window.__lecMeasure=noteAll;   // the tuning panel re-measures after it edits
    // While the tuning panel is up, a chosen segment STAYS chosen: the reader
    // is over at the sliders, not over the spine, and a block that went out the
    // moment the pointer left it is a block they can never watch themselves
    // change. Nothing here is true of the poster — it is ?tools and nothing else.
    const PINNED=/[?&]tools/.test(location.search);
    let hot=-1, open=-1;
    // Without the three columns a hover still lights its segment -- the
    // photograph and the number -- but brings up no block: the only place for
    // one is the panel, and a panel that came and went under a passing mouse
    // would be noise. There, only a click opens.
    const single=matchMedia('(max-width:__NARROW__px)');
    // Whatever panel comes up comes up at its top: a lecture's body as it
    // opens (on a phone, or its scrolling part beside the spine), and the information again when the lecture closes --
    // not wherever it was last left scrolled to.
    const info=document.querySelector('.poster .info');
    let shown=-1;
    function sync(){const lit=single.matches?-1:hot;
      if(open!==shown){shown=open;
        const l=lecs[open];
        if(l)[l.__body,l.querySelector('.scroll')].forEach(e=>{if(e)e.scrollTop=0;});
        // the information goes back to its top whenever a lecture opens or closes;
        // once more a frame on, for iOS, where it is still hidden here (and a
        // flick's momentum can carry on past a single write)
        if(info){info.scrollTop=0;requestAnimationFrame(()=>{info.scrollTop=0;});}
        if(window.__cues)window.__cues();}
      segs.forEach((g,i)=>{
      g.classList.toggle('active',i===open);
      g.classList.toggle('hot',i===hot);
      if(pics[i])pics[i].classList.toggle('on',i===hot||i===open);
      const l=lecs[i];if(!l)return;
      l.classList.toggle('on',i===lit||i===open);
      l.classList.toggle('open',i===open);});
      nos.forEach((n,i)=>n&&n.classList.toggle('on',i===hot||i===open));
      document.querySelectorAll('.sc').forEach(c=>c.classList.toggle('active',+c.dataset.lec===open));
      // another segment hovered while one is open: its head is laid over the
      // open block on a ground of its own (html.peek)
      const pk=open!==-1&&lit!==-1&&lit!==open;
      document.documentElement.classList.toggle('peek',pk);
      if(pk)ground(lecs[hot]);}
    // The green under a peeking head is the page's own at that height: .bg's
    // gradient, which is fixed to the screen, read off at the head's middle.
    // Read off the palette each time, which the reader may have changed.
    const BGV=[[0,'--bg0'],[.7,'--bg1'],[1,'--bg2']];
    function ground(l){if(!l)return;
      const cs=getComputedStyle(document.documentElement);
      const BG=BGV.map(([t,v])=>[t,cs.getPropertyValue(v).trim().split(' ').map(Number)]);
      const b=l.parentNode.getBoundingClientRect();
      const t=Math.min(1,Math.max(0,(b.top+l.offsetTop)/innerHeight));
      const k=t<=BG[1][0]?0:1,[t0,c0]=BG[k],[t1,c1]=BG[k+1],f=(t-t0)/(t1-t0);
      document.documentElement.style.setProperty('--peek-green',
        'rgb('+c0.map((v,i)=>Math.round(v+(c1[i]-v)*f)).join(' ')+')');}
    // Opening a segment brings it to the middle of the screen. Only a click does
    // this — a hover that moved the page would move itself out from under the
    // cursor. The scroll is its own tween because scrollIntoView's smooth scroll
    // has neither a duration nor a curve to set, and the point here is slowness.
    const GLIDE=520, DEAD=24;   // ms end to end; px already near enough to leave alone
    // Starts slow, arrives slow. For a pure ease-in, swap in t=>t*t*t.
    const EASE=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2;
    const still=matchMedia('(prefers-reduced-motion: reduce)');
    let tween=null,dir=0;   // the glide's direction, -1 up or 1 down
    let lastWheel=-1e9,coast=false;
    // On a phone the sheet takes the bottom of the screen, so "the middle" is
    // the middle of what is left above it.
    const narrow=matchMedia('(max-width:__NARROW__px)'),root=document.documentElement;
    // The first segment sits too near the top of the page, and the last too near
    // the bottom, for any scroll to bring them to the middle. So the page is
    // lent the room: exactly as much above or below the spine as the segment
    // needs. Changing the room above moves everything under it, so the scroll
    // is corrected by what the segment moved and nothing on screen jumps; the
    // glide then starts from where the reader was.
    //
    // Lending only ever adds. Room that is on screen cannot be taken away
    // without the page jumping by that much -- open 01, then 02, and the room
    // 01 needed is still right there above the spine -- so what the segment
    // now open no longer needs is handed back by reclaim(), and only the part
    // of it out of sight.
    let pre=0,post=0,want=[0,0];
    function setRoom(p,q){
      pre=p;post=q;
      root.style.setProperty('--pre',p+'px');
      root.style.setProperty('--post',q+'px');}
    // Measured against the bottom of main, not the page's scroll height: an
    // open block hangs past the end of main, and counting what hangs there as
    // room already made lends the last segment too little to reach the middle.
    const main=document.getElementById('content');
    // On a phone the page does not scroll; main does (see the phone's CSS).
    // Every scroll here goes through these. main covers the screen, so a
    // point on the screen is a point in main's box either way.
    const inMain=()=>narrow.matches;
    const getY=()=>inMain()?main.scrollTop:scrollY;
    const setY=y=>{if(inMain())main.scrollTop=y;else scrollTo(0,y);};
    const viewH=()=>inMain()?main.clientHeight:innerHeight;
    const endY=()=>inMain()?main.scrollHeight:scrollY+main.getBoundingClientRect().bottom;
    const maxY=()=>inMain()?main.scrollHeight-main.clientHeight
                           :document.documentElement.scrollHeight-innerHeight;
    // Where the blocks live: beside the spine in .lecs, or on a phone in
    // .sheet, out of main (see .sheet).
    const home=document.querySelector('.lecs'),sheet=document.querySelector('.sheet');
    function house(){const box=narrow.matches?sheet:home;
      lecs.forEach(l=>{if(!l)return;
        if(l.parentNode!==box)box.appendChild(l);
        dress(l,narrow.matches);});}
    // On a phone Sign up and the close are a bar that stays put while the
    // rest of the block scrolls under it (see the phone's .lec rules). The
    // pieces are moved into .lec-bar and .lec-body while the screen is
    // narrow, and put back exactly where they were when it is not.
    function dress(l,on){
      if(on===!!l.__bar)return;
      if(on){
        const bar=document.createElement('div'),body=document.createElement('div');
        bar.className='lec-bar';body.className='lec-body';
        const su=l.querySelector('.signup'),x=l.querySelector('.lec-close');
        const rm=l.querySelector('.lec-room');
        let nx=su.nextSibling;if(rm&&nx===rm)nx=rm.nextSibling;
        l.__home=[su.parentNode,nx];
        [...l.children].forEach(c=>{if(c!==x&&!c.classList.contains('cue'))body.appendChild(c);});
        bar.append(su,x);if(rm)bar.append(rm);l.append(bar,body);l.__bar=bar;l.__body=body;
      }else{
        const bar=l.__bar,body=l.__body,[p,n]=l.__home;
        const su=bar.querySelector('.signup'),x=bar.querySelector('.lec-close');
        [...body.children].forEach(c=>l.insertBefore(c,bar));
        const rm=bar.querySelector('.lec-room');
        p.insertBefore(su,n);if(rm)p.insertBefore(rm,n);l.appendChild(x);
        const cue=l.querySelector(':scope>.cue');if(cue)l.insertBefore(cue,x);
        bar.remove();body.remove();l.__bar=l.__body=null;}}
    house();narrow.addEventListener('change',house);
    // The open block is fixed to the screen (see LEC_CSS), and takes its left
    // edge from where .lecs ends. The page does not scroll sideways, so this
    // only moves with the window.
    const edge=()=>root.style.setProperty('--lecs-r',home.getBoundingClientRect().right+'px');
    edge();addEventListener('resize',edge,{passive:true});
    // Opening beside the spine moves the block from its segment to the top of
    // the screen, and it goes there at once: the head is already showing, so
    // fading it out and in again flashed, and carrying it up read as a scroll.
    // Only the detail, which was not showing, fades in under it.
    function arrive(l){if(!l||still.matches)return;const m=l.querySelector('.more');
      if(m)m.animate([{opacity:0},{opacity:1}],{duration:520,easing:'cubic-bezier(.3,0,.2,1)'});}
    // whether an open block's scroller has anything scrolled up past it (.up)
    const ends=sc=>sc.classList.toggle('up',sc.scrollTop>1);
    const scrolls=lecs.map(l=>l&&l.querySelector('.scroll'));
    scrolls.forEach(sc=>sc&&sc.addEventListener('scroll',()=>ends(sc),{passive:true}));
    // `at` is where on the screen the segment's centre is to land.
    function lend(g,at){
      const b=g.getBoundingClientRect();
      const y=getY()+(b.top+b.bottom)/2-pre;      // the centre, with nothing lent
      const end=endY()-pre-post;
      const p=Math.max(0,Math.round(at-y));
      const q=Math.max(0,Math.round(y-at+viewH()-end));
      want=[p,q];
      if(p<=pre&&q<=post)return;
      setRoom(Math.max(p,pre),Math.max(q,post));
      setY(getY()+g.getBoundingClientRect().top-b.top);}
    // Taken back only as far as it is out of sight -- above the top of the
    // screen for the room above, below the bottom for the room below -- and
    // never below what the open segment still needs, so the page never moves
    // under the reader to get it back. Runs whenever scrolling settles.
    function reclaim(){
      if(tween||(!pre&&!post))return;
      const [wp,wq]=open===-1?[0,0]:want;
      const y=Math.floor(getY());
      const p=Math.max(wp,pre-Math.max(0,y));
      const q=Math.max(wq,post-Math.max(0,Math.floor(endY()-getY()-viewH())));
      if(p===pre&&q===post)return;
      const dy=p-pre;
      setRoom(p,q);if(dy)setY(getY()+dy);}
    addEventListener('scrollend',reclaim,{passive:true});
    main.addEventListener('scrollend',reclaim,{passive:true});
    // Closing gives ALL the lent room back. What is out of sight goes at once
    // (reclaim); what is on screen is scrolled out of sight -- down past the
    // room above, or up off the room below -- and reclaim takes it when the
    // scroll settles. Letting the room itself shrink frame by frame looked the
    // same but re-laid-out the whole spine every frame, which on a phone was
    // anything but smooth.
    function release(){
      tween=null;reclaim();
      if(!pre&&!post)return;
      if(still.matches){setRoom(0,0);return;}
      scrollToY(Math.max(0,Math.min(getY()+pre-post,maxY())));}
    // Where scrollend is missing, a scroll that has been quiet for a moment is
    // taken as settled.
    if(!('onscrollend' in window)){let quiet;
      const settle=()=>{clearTimeout(quiet);quiet=setTimeout(reclaim,160);};
      addEventListener('scroll',settle,{passive:true});
      main.addEventListener('scroll',settle,{passive:true});}
    // A custom property holding a length reads back as its text ("min(440px,
    // 54svh)"), not as px; a probe laid out at that height gives the number.
    const probe=document.createElement('div');
    probe.style.cssText='position:absolute;visibility:hidden;pointer-events:none;width:0';
    document.body.appendChild(probe);
    function cssPx(name){
      probe.style.height=getComputedStyle(root).getPropertyValue(name);
      return probe.offsetHeight;}
    // `clear` (?stay, on a phone): not to the middle, only far enough up that
    // the panel does not cover it, and not at all if it already stands clear
    function glide(g,l,clear){
      const b=g.getBoundingClientRect();
      // on a phone the block is the panel over the foot of the screen, so the
      // segment goes to the middle of everything above it -- the logo floats
      // over the top of that and does not count
      const room=viewH()-(narrow.matches?cssPx('--lec-panel'):0);
      const AIR=10;   // px between its foot and the panel
      if(clear&&b.bottom<=room-AIR){tween=null;want=[0,0];return false;}
      const at=clear?room-AIR-b.height/2:room/2;
      lend(g,at);
      const c=g.getBoundingClientRect();
      const to=Math.max(0,Math.min(getY()+(c.top+c.bottom)/2-at,maxY()));
      if(Math.abs(to-getY())<DEAD)return false;   // nothing moved, so nothing to hold
      scrollToY(to);
      return true;
    }
    // The tween is a main-thread scroll: every frame the whole paint pipeline
    // has to finish inside that frame, and it is moving about 32px a frame
    // across 9,300 elements. The browser's own smooth scroll runs on the
    // compositor, which can move tiles it has already rasterised -- at the
    // price of the duration and the curve, which it does not let you set. On
    // a phone that trade is taken, and it was the smooth one; beside the spine
    // the tween stays, or ?nativeglide there too.
    const NATIVE=/[?&]nativeglide/.test(location.search);
    function scrollToY(to){
      const from=getY(),d=to-from;
      if(still.matches){setY(to);return;}
      if(NATIVE||inMain()){(inMain()?main:window).scrollTo({top:to,behavior:'smooth'});return;}
      const t0=performance.now(),id={};tween=id;dir=Math.sign(d);
      coast=t0-lastWheel<GAP;             // clicked mid-coast
      (function step(now){
        if(tween!==id)return;               // the reader took the scroll back
        const k=Math.min(1,(now-t0)/GLIDE);
        setY(from+d*EASE(k));
        if(k<1)requestAnimationFrame(step);else{tween=null;reclaim();}})(t0);}
    // Hover is read from where the pointer actually is — not from enter/leave on
    // the segments. While the page glides, the spine slides under a cursor that
    // is standing still; the browser queues the boundary events that causes and
    // delivers them on the next real move, interleaved with it, so a late enter
    // could light a segment the cursor had already left and no leave ever came
    // to undo it. One hit test at the last real pointer position cannot go stale.
    //
    // And from the click until the reader moves for real the choice is HELD: the
    // page went there, the reader did not, so nothing under the cursor counts.
    let held=false,px=-1,py=-1,queued=false;
    const at=(x,y)=>{const e=document.elementFromPoint(x,y),g=e&&e.closest&&e.closest('.seg');
      return g?segs.indexOf(g):-1;};
    // a hit test per pointermove is a hit test per mouse report; once a frame is
    // as often as it can be seen.
    // the social cut lights segments from its fixed lens, not the pointer
    function look(){queued=false;if(window.__social||(PINNED&&open!==-1))return;
      const i=at(px,py);if(i!==hot){hot=i;sync();}}
    addEventListener('pointermove',e=>{
      // a finger is never hovering: its moves are a scroll, and a block that
      // came up under a scrolling thumb would be one nobody asked for
      if(e.pointerType==='touch')return;
      if(held&&Math.hypot(e.clientX-px,e.clientY-py)<=3)return;   // the glide's own
      held=false;px=e.clientX;py=e.clientY;
      if(!queued){queued=true;requestAnimationFrame(look);}},{passive:true});
    addEventListener('pointerleave',()=>{held=false;px=py=-1;
      if(PINNED&&open!==-1)return;
      if(hot!==-1){hot=-1;sync();}});
    // A trackpad keeps coasting after the fingers lift, and near the end of
    // the page the wheel events go on arriving with nothing left to scroll. The
    // segments down there are reached by scrolling, so a click on one lands in
    // that coast -- and a glide that any wheel event cancelled was cancelled
    // before it moved, whichever way it was going.
    //
    // A coast is one unbroken stream of events. So the stream that was already
    // running at the click is the reader's last scroll, not a new one, and is
    // let run out; what takes the scroll back is a wheel after a break in it,
    // and then only one going against the glide.
    const GAP=120;   // ms between wheel events that still counts as one stream
    addEventListener('wheel',e=>{
      const now=performance.now(),gap=now-lastWheel;lastWheel=now;
      if(tween){
        if(coast&&gap<GAP)return;
        coast=false;
        if(Math.sign(e.deltaY)===dir)return;}
      tween=null;held=false;},{passive:true});
    ['touchstart','keydown'].forEach(e=>
      addEventListener(e,()=>{tween=null;held=false;},{passive:true}));
    const STAY=/[?&]stay\\b/.test(location.search);
    segs.forEach((g,i)=>{
      // a finger does not hover, so on a phone what is lit is what is open
      g.addEventListener('click',e=>{open=(open===i?-1:i);hot=narrow.matches?open:i;
        sync();                        // renders the block; only then is it measurable
        if(open===i&&!narrow.matches)arrive(lecs[i]);
        if(open===i){note(mores[i]);const sc=scrolls[i];
          if(sc){sc.scrollTop=0;setTimeout(()=>ends(sc),300);}}
        // ?stay: the last segment opens where it stands, the page does not
        // carry it to the middle; on a phone it moves only as far as it takes
        // to come out from under the panel
        const stay=STAY&&i===segs.length-1;
        if(open===i&&stay&&!narrow.matches){tween=null;held=false;want=[0,0];}
        else if(open===i){px=e.clientX;py=e.clientY;held=glide(g,lecs[i],stay);}
        else release();
        e.stopPropagation();});
    });
    // The calendar's cards open the same blocks, from a button instead of a
    // segment: no hover. Beside the spine the calendar stays put; on a phone the
    // card goes to the middle of what is left above the panel, as a segment does.
    document.querySelectorAll('.sc').forEach(c=>{const i=+c.dataset.lec;
      c.addEventListener('click',e=>{open=(open===i?-1:i);hot=-1;
        sync();
        if(open===i){if(!narrow.matches)arrive(lecs[i]);note(mores[i]);const sc=scrolls[i];
          if(sc){sc.scrollTop=0;setTimeout(()=>ends(sc),300);}
          if(narrow.matches){px=e.clientX;py=e.clientY;held=glide(c,lecs[i],STAY&&i===segs.length-1);}}
        else release();
        e.stopPropagation();});});
    // The open block takes clicks now -- to select its text, to follow its
    // link -- and none of them should reach the document and close it.
    lecs.forEach(l=>{if(!l)return;
      l.addEventListener('click',e=>e.stopPropagation());
      // the phone's panel has its own way out
      l.querySelector('.lec-close').addEventListener('click',e=>{e.stopPropagation();
        open=-1;hot=-1;sync();release();});});
    // Where the poster ends is where the spine, and the grid under it, begin.
    // (The poster used to fill the whole first screen, title pushed down to
    // its foot; with the heading now at the top it is simply read in order.)
    const poster=document.querySelector('.poster');
    function intro(){
      if(!narrow.matches){root.style.removeProperty('--poster-h');return;}
      root.style.setProperty('--poster-h',poster.offsetHeight+'px');
    }
    addEventListener('resize',()=>{if(open!==-1)note(mores[open]);},{passive:true});
    intro();
    if(document.fonts&&document.fonts.ready)document.fonts.ready.then(intro);
    addEventListener('resize',intro,{passive:true});
    // A click outside closes everything, and it says where the pointer is:
    // a click does not have to be preceded by a move, so its own coordinates
    // are the only ones that are certainly current. Pinned, it closes nothing:
    // clicking the open segment again is the way back out.
    document.addEventListener('click',e=>{if(PINNED)return;
      open=-1;held=false;px=e.clientX;py=e.clientY;look();sync();release();});
    sync();
  })();
  const lens=document.getElementById('lens'), q=new URLSearchParams(location.search);
  if(q.get('lens'))lens.style.setProperty('--lens',q.get('lens')+'px');
  if(q.get('feather'))lens.style.setProperty('--feather',q.get('feather')+'px');
  if(q.get('lenscolor')){const h=q.get('lenscolor').replace('#','');
    lens.style.setProperty('--lens-rgb',
      [0,2,4].map(i=>parseInt(h.substr(i,2),16)).join(' '));}
  if(q.has('bakedlens'))lens.classList.add('baked');
  if(q.has('scrollgrain')){const g=document.querySelector('.grain');if(g)g.classList.add('scroll');}
  if(q.get('cell'))document.documentElement.style.setProperty('--cell',q.get('cell')+'px');
  // Two switches for judging what the blending costs, on the machine it is being
  // judged on. Both of these are full-viewport composites and they are stacked:
  // the lens blends with everything under it and moves with the pointer, and the
  // grain blends over everything including the lens. ?nolens / ?nograin / ?flat.
  if(q.has('nolens')||q.has('flat')||q.has('plain')||(!window.__social&&(matchMedia('(pointer:coarse)').matches||matchMedia('(hover:none)').matches)))lens.remove();   // touch screens: no lens at all
  if(q.has('nograin')||q.has('flat')||q.has('plain')){const g=document.querySelector('.grain');if(g)g.remove();}
  // ?nogrid drops the dotted grid. On a phone it is main's own background,
  // scrolling with it (attachment:local), and may be repainted every frame
  // of a scroll rather than moved.
  if(q.has('nogrid')||q.has('plain'))document.documentElement.classList.add('nogrid');
  // ?nofilter drops the backlight: one SVG filter chain per role, over a filter
  // region 3.4x the box in each direction, which is 11x the area to rasterise.
  if(q.has('nofilter')||q.has('plain'))
    document.querySelectorAll('.t .slab').forEach(e=>e.remove());
  // Three knives for the type, each cutting one suspect and nothing else.
  // ?nodilate  the feMorphology only -- the slowest primitive in the chain,
  //            roughly O(radius^2) per pixel, and the radius is in device px.
  // ?tight     the filter REGION: 340% of the box each way is 11x its area,
  //            and the halo only ever needs about 3 sigma of margin.
  // ?onelayer  everything but the crisp copy: no slab, no bloom, no tight,
  //            no ink. Tests the five-times-over rendering rather than any
  //            one effect in it.
  if(q.has('nodilate'))
    document.querySelectorAll('[data-bl=dilate]').forEach(e=>e.setAttribute('radius','0'));
  if(q.has('tight'))
    document.querySelectorAll('filter[id^=bl-]').forEach(f=>{
      f.setAttribute('x','-40%');f.setAttribute('y','-90%');
      f.setAttribute('width','180%');f.setAttribute('height','280%');});
  if(q.has('onelayer'))
    document.querySelectorAll('.t .slab,.t .bloom,.t .tight,.t .ink').forEach(e=>e.remove());
  // ?onelayer said the cost is the copies, not the primitives. One switch per
  // copy, then, so what each one is worth can be weighed against what it costs:
  //   slab   the backlight silhouette (?nofilter)
  //   bloom  the text blurred wide, in the bloom colour
  //   tight  transparent text carrying two text-shadows
  //   ink    the text blurred slightly, under the crisp copy
  ['bloom','tight','ink'].forEach(n=>{
    if(q.has('no'+n))document.querySelectorAll('.t .'+n).forEach(e=>e.remove());});
  if(q.has('nocache'))
    document.querySelectorAll('.poster>*').forEach(e=>e.style.willChange='auto');
  if(q.has('base')){const b=document.querySelector('.spine.base');if(b)b.style.willChange='transform';}
  // ?nostroke: every cell draws its own dashed outline, and a dashed stroke is
  // walked dash by dash at raster time -- 4766 cells x ~22 dashes is ~100k
  // segments per repaint of the spine, at whatever the device pixel ratio is.
  if(q.has('nostroke')||q.has('plain')){
    const st=document.createElement('style');
    st.textContent='.cells rect{stroke:none}';document.head.appendChild(st);}
  // a high-polling-rate mouse fires far more than once a frame, and the lens blends
  // against the whole page, so each write is expensive: coalesce onto one frame.
  let lx=0,ly=0,lqueued=false;
  addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;lx=e.clientX;ly=e.clientY;
    if(lqueued)return;lqueued=true;
    requestAnimationFrame(()=>{lqueued=false;
      lens.style.transform=`translate(${lx}px,${ly}px) translate(-50%,-50%)`;});},{passive:true});
  addEventListener('pointerleave',()=>{lens.style.transform='translate(-1000px,-1000px)';});
  // size ▓ so its ink exactly fills a cell, whichever monospace font actually resolved
  (function(){
    const t=document.querySelector('.glyphs text');if(!t)return;
    const c=document.createElement('canvas').getContext('2d');
    c.font='100px '+getComputedStyle(t).fontFamily;
    const m=c.measureText('▓'), a=m.actualBoundingBoxAscent/100, d=m.actualBoundingBoxDescent/100;
    if(!(a+d))return;
    const CELL=1.6, fs=CELL/(a+d);
    document.querySelectorAll('.glyphs').forEach(g=>{
      g.style.setProperty('--gfs',fs.toFixed(4)+'px');
      g.style.setProperty('--gdy',(CELL*a/(a+d)-CELL/2).toFixed(4)+'px');});
  })();
  // cells: ~5% show a hieroglyph animal at a time, 7s each, then another cell
  // takes over. While one is up, its cell takes that glyph's colour as a solid
  // block and the animal is drawn black on the light tones, white on the dark.
  //
  // None of that touches the drawing. The base is read once for where the cells
  // are and what colour each one is, and everything after that is written into
  // the layer above it, out of a pool made at the start: an opaque block in the
  // cell's own colour, which hides the ▓ beneath it, and the animal over that.
  // The animal overhangs its cell, and being in the layer above is what puts it
  // over its neighbours -- the old drawing had to re-order nodes to manage it.
  (function(){
    if(/[?&](noanim|plain)/.test(location.search))return;
    const SYMS=Array.from('𓃠𓃰𓃱𓃯𓃸𓃵𓃗𓃙𓃟𓄀𓄁𓄂𓄃𓃚𓃛𓃜𓃞𓃓𓃔𓃕𓃖𓃦𓃬𓃷𓃹𓃻𓃾𓄅𓄇𓆈𓆉𓆌𓆏𓆗𓆙𓆐𓆓𓆊𓆣𓆤𓆦𓆧𓆨𓆝𓆡𓅂𓅐𓅓𓅟𓅮𓅰𓆀');
    const SHARE=0.05, HOLD=7000, TICK=250, NS='http://www.w3.org/2000/svg';
    const base=document.querySelector('.spine.base'),
          host=document.querySelector('.spine.anim .glyphs');
    if(!base||!host)return;
    // One read of the drawing, and it is never read or written again.
    const glyphs=[...base.querySelectorAll('.glyphs text')];if(!glyphs.length)return;
    const rects=new Map([...base.querySelectorAll('.cells rect')]
      .map(r=>[r.dataset.c+','+r.dataset.r,r]));
    const cell=glyphs.map(t=>{const r=rects.get(t.dataset.c+','+t.dataset.r);
      return {c:+t.dataset.c, r:+t.dataset.r, col:(t.getAttribute('fill')||'').toUpperCase(),
              x:+r.getAttribute('x'), y:+r.getAttribute('y'),
              w:+r.getAttribute('width'), h:+r.getAttribute('height')};});
    // perceived brightness; the cut sits just above the accent orange (156) and
    // below the cream-orange midpoint (196) and the green of the holes (172), so
    // only the darkest tone of the ramp takes white ink.
    // A chosen palette recolours the cells in CSS, so the tone is looked up
    // there -- the attribute is always the drawing's own.
    const TONE=__SPINETONES__;
    const tone=c=>TONE[c]&&getComputedStyle(document.documentElement)
      .getPropertyValue(TONE[c]).trim()||c;
    const light=c=>{c=tone(c);const n=parseInt(c.slice(1),16);
      return !isNaN(n)&&((n>>16&255)*299+(n>>8&255)*587+(n&255)*114)/1000>165;};
    const idx=new Map(cell.map((d,i)=>[d.c+','+d.r,i]));
    const TARGET=Math.round(cell.length*SHARE);
    // the pool: one block and one animal each, made once, moved and recoloured
    const pool=[];
    for(let k=0;k<TARGET;k++){
      const g=document.createElementNS(NS,'g');
      const b=document.createElementNS(NS,'rect'), t=document.createElementNS(NS,'text');
      t.setAttribute('class','h');g.append(b,t);g.style.display='none';
      host.appendChild(g);pool.push({g,b,t});}
    const spare=pool.slice(), slot=new Map(), active=new Set(), due=new Map();
    const rnd=n=>Math.floor(Math.random()*n);
    const free=i=>{const d=cell[i];return !active.has(i)&&
      ![[1,0],[-1,0],[0,1],[0,-1]].some(([dc,dr])=>{
        const j=idx.get((d.c+dc)+','+(d.r+dr));return j!==undefined&&active.has(j);});};
    function on(i,first){
      const p=spare.pop();if(!p)return false;
      const d=cell[i];
      p.b.setAttribute('x',d.x);p.b.setAttribute('y',d.y);
      p.b.setAttribute('width',d.w);p.b.setAttribute('height',d.h);
      p.b.setAttribute('fill',d.col);
      p.t.setAttribute('x',d.x+d.w/2);p.t.setAttribute('y',d.y+d.h/2);
      p.t.setAttribute('fill',light(d.col)?'#000':'#fff');
      p.t.textContent=SYMS[rnd(SYMS.length)];
      p.g.style.display='';
      slot.set(i,p);active.add(i);
      due.set(i,performance.now()+(first?Math.random()*HOLD:HOLD));
      return true;}
    function off(i){const p=slot.get(i);if(p){p.g.style.display='none';spare.push(p);}
      slot.delete(i);active.delete(i);due.delete(i);}
    function spawn(first){for(let k=0;k<80;k++){const i=rnd(cell.length);
      if(free(i)&&on(i,first))return true;}return false;}
    for(let n=0;n<TARGET*3&&active.size<TARGET;n++)spawn(true);
    // Everything that falls due in one TICK is done together: the layer is
    // small, but a write to it is still a write, and four a second is enough.
    setInterval(()=>{
      if(document.hidden)return;
      const now=performance.now(),expired=[];
      due.forEach((at,i)=>{if(at<=now)expired.push(i);});
      expired.forEach(off);
      for(let n=0;n<expired.length&&active.size<TARGET;n++)spawn(false);
    },TICK);
  })();
</script>
</main>
'''

# The copy, as plain text. A blank line starts a paragraph, a single newline is a
# line break — one rule, so the tools panel can hand the same text back and the
# export pastes straight in here.
COPY = dict(
    join='Sign up',                # underlined, with its arrow, by .t-join
    joinzh='中文版介绍',        # the same, under it
    edition='[te editions\u2009\u2197]',
    title='Spinal Memory',
    tag='Research and Practice on Non-Human Animals',
    desc='[Intro]\n'
         'Spinal Memory, the 4th issue of te magazine, grew out of a reflection on '
         'the imagining of non-human animals\u2014examining how humans control, domesticate, '
         'and make use of animal bodies, while also trying to sketch out a new, open-ended '
         'relationship not yet fixed in form, one that reaches toward the future. As an '
         'extension of this issue, we are launching our first online lecture series, '
         'inviting 10 speakers to give 9 online lectures.'
         '\n\n'
         'Each speaker approaches this theme in a completely different way: years of '
         'companionship and careful field observation, or history, design, writing, '
         'moving image, archives, and data. How should we '
         'approach, investigate, or simply imagine what it might mean to live alongside '
         'non-human animals? And from there, how do we turn that into practice and research? '
         'Weaving together text and practice, each speaker unfolds their own way of working, '
         'sometimes out in the open landscapes of pasture and forest, sometimes back at a '
         'worktable or in an archive.',
    facts='[Suggested price]\n$10'
         '\n\n'
         '[Duration]\n1.5 hours per lecture (including Q&A)'
         '\n\n'
         '[Note]\nRegistrants will receive a replay link valid for two months after the '
         'lecture; replays do not include the live Q&A'
         '\n\n'
         '[Digital Reading Room]\n'
         'For our participants, alongside the lecture series, we will also build a Digital Reading Room, '
         'gathering further readings and moving-image material prepared by the speakers. '
         'The conversation between creators, scholars, and audiences won\u2019t end with a '
         'single talk. It will keep opening up through ongoing reading, response, and '
         'addition, and through thinking together about our sympoiesis with all living '
         'things.',
)


# tag -> the element each role's copy is wrapped in. The logo is a drawing, the
# description is two paragraphs, so neither is a single text element.
# Where a [[link]] in the copy goes, by its text.
LINKS = {'Digital Reading Room': '#',
         'ZOO Index': 'https://zooindex.net/',
         'Institute of Critical Zoologists': 'https://www.criticalzoologists.org/main.html',
         'Interspecies Library': 'https://interspecieslibrary.com/'}

ROLE_TAG = dict(logo='div', join='p', joinzh='p', edition='div', title='h1', tag='p', info='p', desc='div', facts='div',
                lecd='p', lecw='p', lect='p', lecl='div', lecb='div', lecbio='div', leccap='p',
                lecno='p', lecs='p', lecx='span', cue='p', viewt='span', schedh='span')


def copy_html(role, text):
    """Plain text in, markup out. Only the roles wrapped in a div can hold
    paragraphs; the rest are a single text element, so every newline is a break.
    In a div, a paragraph that opens with a `[Label]` line opens with a chip,
    `[[text]]` anywhere is a link to LINKS[text], and `*text*` is italic."""
    esc = lambda t: t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    link = lambda t: re.sub(r'\[\[(.+?)\]\]', lambda m: f'<a href="{LINKS.get(m[1], "#")}" '
                            f'target="_blank" rel="noopener">{m[1]}</a>', t)
    paras = [p for p in re.split(r'\n\s*\n', text.strip()) if p.strip()]
    em = lambda t: re.sub(r'\*([^*]+)\*', r'<em>\1</em>', t)
    br = lambda p: '<br>'.join(em(link(esc(line))) for line in p.split('\n'))
    def para(p):
        whole = re.fullmatch(r'\[([^\[\]]+)\]', p.strip())
        if whole:
            return f'<p class="chip"><span>{br(whole[1])}</span></p>'
        head, _, rest = p.strip().partition('\n')
        m = re.fullmatch(r'\[([^\[\]]+)\]', head.strip())
        if m:
            return (f'<p class="chip"><span>{esc(m[1])}</span></p>'
                    + (f'<p>{br(rest)}</p>' if rest.strip() else ''))
        return f'<p>{br(p)}</p>'
    if ROLE_TAG[role] == 'div':
        return ''.join(para(p) for p in paras)
    return '<br>'.join(br(p) for p in paras)


# The palette a reader chose, put on before anything is painted: from ?theme=
# first (a link can carry one), then from what this browser remembers. The
# default is no attribute at all, so the page as drawn is the page untouched.
THEME_KEY = 'te-theme'
THEME_PICK = ('<script>(function(){'
    f'const T={json.dumps([n for n in THEMES if n != THEME_DEFAULT])},K="{THEME_KEY}";'
    'let t=new URLSearchParams(location.search).get("theme");'
    'if(!t)try{t=localStorage.getItem(K);}catch(e){}'
    'if(T.includes(t))document.documentElement.dataset.theme=t;'
    '})();</script>')


def swatches(script=True, cls='themes'):
    """The palettes, as a band of swatches: in the bottom right beside the
    spine, and on a phone, where that corner is gone, a band of its own on
    the page itself (themes-m) -- not in the fixed head, where iOS drew a
    ghost of it over the logo and over an open lecture. Both are on the page
    and CSS shows one; the script, written once with the second, serves both.
    A choice is remembered on this browser; where storage is refused it
    lasts the visit."""
    btn = ''.join(f'<button type="button" data-t="{n}" aria-label="{n} colours"></button>'
                  for n in THEMES)
    js = ('<script>(function(){'
          f'const K="{THEME_KEY}",D="{THEME_DEFAULT}",h=document.documentElement;'
          'const bs=[...document.querySelectorAll(".themes button")];'
          'const mark=()=>{const c=h.dataset.theme||D;'
          'bs.forEach(b=>b.setAttribute("aria-pressed",b.dataset.t===c));};'
          'bs.forEach(b=>b.addEventListener("click",()=>{const t=b.dataset.t;'
          'if(t===D)delete h.dataset.theme;else h.dataset.theme=t;'
          'try{localStorage.setItem(K,t);}catch(e){}'
          # and still the logo's light could hold the last palette's, square at
          # the edge, between green and paper most of all. Put back in its
          # place, a block is drawn from nothing: every piece of type is, once,
          # so no light painted in the last palette is left to reuse.
          'document.querySelectorAll(".t").forEach(e=>e.parentNode.insertBefore(e,e.nextSibling));'
          # That was not enough for the logo: the stale light is in the layer
          # of the fixed head it sits on, outside the logo's own box, and only
          # a new layer is painted whole. So the head itself goes back in its
          # place, and the information panel inside it keeps where it was
          # scrolled to.
          'const P=document.querySelector(".poster");if(P){const i=P.querySelector(".info"),y=i?i.scrollTop:0;'
          'P.parentNode.insertBefore(P,P.nextSibling);if(i)i.scrollTop=y;}'
          'mark();dispatchEvent(new Event("themechange"));}));'
          'mark();})();</script>')
    return (f'<div class="{cls}" role="group" aria-label="colours">{btn}</div>'
            + (js if script else ''))


def corners():
    """One div per corner that has anything in it, holding its roles in order."""
    out = []
    for corner in CORNERS:
        roles = at_corner(corner)
        if not roles and corner != 'foot-r':
            continue
        inner, box, href = '', None, None
        for r in roles:
            b, h = ROLES[r].get('box'), ROLES[r].get('href')
            if h != href and href:
                inner += '</a>'
            if b != box:
                inner += ('</div>' if box else '') + (f'<div class="{b}">' if b else '')
                box = b
            if h != href and h:
                inner += f'<a class="role-link" href="{h}" target="_blank" rel="noopener">'
            href = h
            inner += (layers(ROLE_TAG[r], r, LOGO, **{'aria-label': 'te'}) if r == 'logo'
                      else layers(ROLE_TAG[r], r, copy_html(r, COPY[r])))
        inner += ('</a>' if href else '') + ('</div>' if box else '')
        if corner == 'foot-r':
            inner += swatches(script=False)
        out.append(f'  <div class="{corner}">{inner}</div>')
    return '\n'.join(out)


LEC_IMAGES = 'images/lectures'
LEC_IMAGE_MAX = 1400   # px, the long side of the copy the page loads
LEC_FACE_MAX = 800     # a portrait is shown at half the measure, uncropped


def web_copy(path, web, size):
    """The original as an sRGB JPEG no longer than `size` on its long side.
    Print originals come in CMYK, and a plain convert() gets their colours
    wrong; their own ICC profile is the way across."""
    import io
    from PIL import Image, ImageCms, ImageOps
    im = ImageOps.exif_transpose(Image.open(path))
    icc = im.info.get('icc_profile')
    if im.mode == 'CMYK' and icc:
        im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                       ImageCms.createProfile('sRGB'), outputMode='RGB')
    im = im.convert('RGB')
    im.thumbnail((size, size), Image.LANCZOS)
    os.makedirs(os.path.dirname(web), exist_ok=True)
    im.save(web, quality=84, optimize=True, progressive=True)


def lec_img(name, size=None, **attrs):
    """An <img> with its own width and height on it, so the box is the right
    shape before the file arrives: the detail's height is measured to open it,
    and an image that loaded later would push its bottom off. None if the file
    is not there yet -- the lecture goes up without it."""
    from PIL import Image
    path = os.path.join(REPO, LEC_IMAGES, name)
    if not os.path.exists(path):
        print(f'  missing {LEC_IMAGES}/{name} -- left out')
        return None
    # Whatever size the file comes in, the page gets a copy no longer than
    # LEC_IMAGE_MAX on its long side, made here and remade when the original
    # changes -- so an original can go in straight off the camera.
    # The copy's name is the original's, folder and all, lower-cased with
    # anything but letters and digits made a hyphen: no spaces in a URL.
    slug = re.sub(r'[^a-z0-9]+', '-', os.path.splitext(name)[0].lower()).strip('-')
    web = os.path.join(REPO, LEC_IMAGES, 'web', slug + '.jpg')
    if not os.path.exists(web) or os.path.getmtime(web) < os.path.getmtime(path):
        web_copy(path, web, size or LEC_IMAGE_MAX)
    w, h = Image.open(web).size
    src = os.path.relpath(web, REPO)
    extra = ''.join(f' {k}="{v}"' for k, v in attrs.items())
    return (f'<img src="{src}" width="{w}" height="{h}" alt="" '
            f'loading="lazy" decoding="async"{extra}>'), w / h


def lec_replay(lec):
    """The recording: a poster frame and a play button, nothing loaded from
    YouTube but the frame itself until it is clicked (REPLAY_JS swaps in the
    player). Sits above the description, as it is what a past lecture is for."""
    vid = lec.get('replay')
    if not vid:
        return ''
    title = html.escape(f"{lec['who']} \u2014 {lec['what']}", quote=True)
    return ('<div class="lec-replay">'
            + layers('div', 'lecl', copy_html('lecl', '[Replay]'))
            + f'<button class="rp" type="button" data-id="{vid}" data-title="{title}" '
              f'aria-label="Play the replay">'
              f'<img src="https://i.ytimg.com/vi/{vid}/hqdefault.jpg" alt="" '
              f'loading="lazy" decoding="async">'
              '<span class="rp-play" aria-hidden="true"></span></button></div>')


REPLAY_JS = (
    '<script>document.addEventListener("click",e=>{'
    'const b=e.target.closest&&e.target.closest(".rp");if(!b)return;'
    'const f=document.createElement("iframe");'
    'f.src="https://www.youtube-nocookie.com/embed/"+b.dataset.id+"?autoplay=1&rel=0";'
    'f.title=b.dataset.title;f.allowFullscreen=true;'
    'f.allow="autoplay; encrypted-media; fullscreen; picture-in-picture";'
    'f.referrerPolicy="strict-origin-when-cross-origin";'
    'b.replaceWith(f);f.focus();},true);</script>')


ROOM_CSS = '''
  /* A finished lecture swaps Sign up for its replay: the same place and type,
     a play mark before the words and a lock after them. The lock opens the
     password field at the top of the detail; the password opens the replay's
     own page (.rpage, below). */
  .lec button.signup{appearance:none;background:none;border:0;padding:0;font:inherit;
    text-align:left;cursor:pointer;max-width:100%}
  .lec .signup .pl{display:inline-block;width:.95em;height:.95em;margin-right:.32em;
    vertical-align:-.13em;overflow:visible}
  /* the entry's second line: how long the replay is offered */
  .lec .signup .rexp{display:block;margin-top:.45em;font-size:.82em;letter-spacing:.035em;
    line-height:1.1;text-align:left}
  .lec .signup .lk{display:inline-block;width:.72em;height:.84em;margin-left:.2em;
    vertical-align:-.04em;overflow:visible}
  /* The code. Everything on it is the poster's layered type: the hint, the box
     with what is typed in it, Open, Cancel. A box is drawn as a chip is -- a
     1px border in the layer's own colour -- so it takes the same glow as the
     words, and the light comes in from the edge. The field is clear and under
     the ghost: it keeps the caret and the keys. Open is a filled box with the
     yellow word on it; Cancel is its box and its word. What is typed is shown
     as typed. */
  .lec .lec-room{margin-top:calc(var(--lec-lead) + 12px);margin-bottom:0;color:var(--a-ink)}
  .lec .lec-room[hidden],.lec .room-err[hidden]{display:none}
  .lec .more-in>.lec-room{margin-top:calc(var(--lec-lead) + 14px)}
  .lec .room-form{display:flex;flex-wrap:wrap;gap:8px 6px;align-items:stretch;margin:8px 0 0}
  .lec .room-field{position:relative;flex:1 1 7em;min-width:0;display:block}
  .lec .room-form input{position:absolute;inset:0;z-index:1;display:block;box-sizing:border-box;
    width:100%;height:100%;min-width:0;margin:0;padding:0 .8em;font:inherit;font-size:__RPD__;
    letter-spacing:.035em;color:transparent;-webkit-text-fill-color:transparent;
    caret-color:var(--b-ink);background:transparent;border:0;border-radius:0;outline:0}
  .lec .room-ghost{display:block;pointer-events:none}
  /* The backlight slab is the silhouette of the block, cut at a threshold. A
     hollow wide box gives it a ring and a word, which it fills in as a smear;
     so on that layer only the box is solid, and the light behind it is one even
     panel with the halo round it, as a chip's is. The other layers draw the
     border and the word. */
  .lec .room-field .slab .rbox{background:currentColor}
  .lec .room-ghost .t,.lec .room-form button .t{--maxw:none;width:auto}
  .lec .room-form .rbox{display:block;box-sizing:border-box;line-height:1;
    padding:.58em .8em .55em;border:1px solid currentColor;border-radius:0;white-space:nowrap;
    overflow:hidden;text-align:center}
  .lec .room-field .rbox{width:100%;text-align:left}
  .lec .room-field.is-empty .rtxt{opacity:.65}
  /* Open and Cancel are one width, so neither is the wider; they travel as a
     pair, beside the field if the line has room and under it if not */
  .lec .room-btns{display:flex;gap:6px;flex:0 0 auto}
  .lec .room-form .room-go,.lec .room-form .room-cancel{flex:0 0 4.9em;width:4.9em}
  .lec .room-form button .rbox{width:100%;padding-left:0;padding-right:0}
  /* Open is set as the switch's chosen half is -- a block filled with the
     layer's own colour, its word the glow's yellow -- but the fill is on the two
     crisp layers only. Filled on every layer, the blur and the slab work from
     the block's whole area and it lights several times a hollow box (Cancel) of
     the same size; so the light comes from its edge, as Cancel's does. */
  .lec .room-go :is(.ink,.core) .rfill{background:currentColor}
  .lec .room-go :is(.ink,.core) .rtxt{color:var(--glow)}
  .lec .room-form button{appearance:none;background:none;border:0;border-radius:0;margin:0;
    padding:0;cursor:pointer;color:inherit;display:block}
  .lec .room-form button:disabled{opacity:.5;cursor:default}
  .lec .room-form button:focus-visible{outline:2px solid var(--a-ink);outline-offset:2px}
  .lec .room-err{flex:1 1 100%}
  .lec button.signup:focus-visible{outline:2px solid var(--a-ink);outline-offset:3px}

  /* The replay's page: the whole window, over the poster, black in every
     palette -- it is a screening, so it does not take the page's ground, and
     its ink is a fixed warm white rather than the palette's. A bar with the way
     home, the lecture's head, the player, and under it what the lecture's
     detail holds: the description, its pictures, the speakers. */
  .rpage{position:fixed;inset:0;z-index:500;overflow-y:auto;overscroll-behavior:contain;
    color:#ECE8DD;color-scheme:dark;font-family:var(--font-sans);background:#000}
  .rpage[hidden]{display:none}
  .rpage:focus{outline:none}
  html.rpage-on{overflow:hidden}
  .rpage-bar{position:sticky;top:0;z-index:2;padding:14px 20px;
    background:linear-gradient(#000,rgba(0,0,0,0))}
  .rpage-back{appearance:none;background:none;border:0;padding:6px 0;margin:0;font:inherit;
    font-size:15px;color:inherit;cursor:pointer;text-decoration:underline;
    text-decoration-thickness:1px;text-underline-offset:.18em}
  .rpage-back:focus-visible{outline:2px solid currentColor;outline-offset:3px}
  .rpage{--rp-pad:var(--pad)}   /* the page's own margin: 24px, 16px on a phone */
  .rpage-in{max-width:1120px;margin:0 auto;padding:12px var(--rp-pad) 120px;box-sizing:border-box}
  .rpage-bar{padding-left:var(--rp-pad);padding-right:var(--rp-pad)}
  /* the lecture block's head: the same order, steps (t14 / t16 / t20), tracking
     and leading, and the same gaps -- 18px from the date to who, 4px to the
     title, then the chip */
  .rpage-head{max-width:46em}
  .rpage-head p,.rpage-head h1{margin:0;font-weight:400}
  .rpage-d{font-size:__RPD__;letter-spacing:.035em;line-height:.98}
  .rpage-head .rpage-w{margin-top:18px;font-size:__RPW__;letter-spacing:.017em;line-height:.95}
  .rpage-head .rpage-t{margin-top:4px;font-size:__RPT__;letter-spacing:-.02em;line-height:1}
  .rpage-head .rpage-exp{margin-top:10px;font-size:__RPD__;letter-spacing:.035em;line-height:1.1;opacity:.85}
  .rpage-head .rpage-chips{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;font-size:__RPD__;letter-spacing:.035em}
  /* the lecture block's chip, as .t .chip draws it: .78 of the line's size, the
     padding trimmed to the capitals where text-box is supported */
  .rpage-chip{display:inline-block;font-size:.78em;line-height:1;padding:.3em .6em .16em;
    border:1px solid currentColor;border-radius:999px}
  @supports (text-box:trim-both cap alphabetic){
    .rpage-chip{text-box:trim-both cap alphabetic;padding:.38em .6em}
  }
  .rpage-player{margin-top:28px}
  .rpage-player .lec-replay{margin:0}
  .rpage-extra{margin-top:20px;font-size:15px;line-height:1.4;max-width:60ch}
  .rpage-extra:empty{display:none}
  .rpage-extra>*+*{margin-top:12px}
  .rpage-note{white-space:pre-line}
  .rpage-links{list-style:none;margin:0;padding:0}
  .rpage-links li{padding:3px 0}
  .rpage a{color:inherit;text-decoration:underline;text-underline-offset:.18em}
  .rpage-about{margin-top:44px;max-width:62ch;font-size:16px;line-height:1.4}
  .rpage-pics{max-width:1100px}
  .rpage-about p{margin:0}
  .rpage-about p+p{margin-top:1em}
  .rpage-pics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));
    gap:10px;margin-top:36px}
  .rpage-pics img{width:100%;height:auto;display:block}
  .rpage-pics figure{margin:0}
  .rpage-cap{margin:6px 0 0;font-size:13px;line-height:1.35}
  .rpage-cap-all{margin-top:10px;max-width:62ch}
  .rpage-sps{margin-top:40px;display:grid;gap:28px;max-width:62ch}
  .rpage-sp{display:grid;grid-template-columns:132px 1fr;gap:18px;align-items:start}
  .rpage-sp .face{width:100%;height:auto;display:block}
  .rpage-sp .bio{font-size:15px;line-height:1.4}
  .rpage-sp .bio p{margin:0}
  .rpage-sp .bio p+p{margin-top:.8em}
  .rpage-sp .name{margin:0 0 .5em;font-weight:500}
  @media (max-width:600px){
    .rpage-bar{padding-top:10px;padding-bottom:10px}
    .rpage-in{padding-top:8px;padding-bottom:96px}
    .rpage-player{margin-top:22px}
    .rpage-sp{grid-template-columns:96px 1fr;gap:14px}
  }
'''

# The script. The sealed data is read from #room-data; a lecture opens when its
# password decrypts its entry (PBKDF2-SHA256 -> AES-256-GCM, as tools/seal.js
# wrote it). Nothing is built with innerHTML: what comes out of the ciphertext
# is set as text, a link must be https, a video id a plain id. The player is
# the replay frame (.rp, REPLAY_JS); it is put in the page when it opens and
# taken out when it closes, so closing stops the video.
ROOM_JS = r'''<script>(function(){
  const dat=document.getElementById("room-data");if(!dat)return;
  const D=JSON.parse(dat.textContent),h=document.documentElement;
  const b64=x=>Uint8Array.from(atob(x),c=>c.charCodeAt(0));
  const el=(t,c,txt)=>{const n=document.createElement(t);if(c)n.className=c;if(txt!=null)n.textContent=txt;return n;};
  const OPEN="M3.2 6V4.2a2.8 2.8 0 0 1 5.5-.7";
  // What a code has opened is kept in this browser (localStorage): the decrypted
  // entry, the start of its ciphertext, and when. A lecture that is sealed again
  // is a new lock (new ciphertext) and drops the key kept for the old one; and
  // two months on it is dropped anyway, as the replay's own note says.
  const KEY="te-replay",TTL=62*864e5,fp=i=>D.rooms[i].ct.slice(0,24);
  const mem=()=>{try{return JSON.parse(localStorage.getItem(KEY))||{};}catch(e){return {};}};
  // a kept key ends two months (62 days) on or at the replay's last day, whichever is first
  const endOf=u=>{const d=u&&new Date(u+"T23:59:59");return d&&!isNaN(d)?+d:Infinity;};
  const keep=(i,r,u)=>{try{const m=mem();m[i]={f:fp(i),t:Date.now(),x:Math.min(Date.now()+TTL,endOf(u)),r:r};
    localStorage.setItem(KEY,JSON.stringify(m));}catch(e){}};
  const kept=i=>{const m=mem()[i];
    return m&&m.f===fp(i)&&Date.now()<(m.x||m.t+TTL)&&m.r&&typeof m.r==="object"?m.r:null;};
  let current=null;
  async function unlock(i,pw){
    if(!(window.crypto&&crypto.subtle))throw new Error("secure");
    const s=D.rooms[i],km=await crypto.subtle.importKey("raw",new TextEncoder().encode(pw.normalize("NFKC")),"PBKDF2",false,["deriveKey"]);
    const key=await crypto.subtle.deriveKey({name:"PBKDF2",salt:b64(s.salt),iterations:D.iter,hash:"SHA-256"},km,{name:"AES-GCM",length:256},false,["decrypt"]);
    return JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({name:"AES-GCM",iv:b64(s.iv)},key,b64(s.ct))));}
  function fill(pg,r){
    const slot=pg.querySelector(".rpage-player"),ex=pg.querySelector(".rpage-extra");
    slot.textContent="";ex.textContent="";
    if(/^[\w-]{6,20}$/.test(r.replay||"")){
      const w=el("div","lec-replay"),b=el("button","rp");b.type="button";
      b.dataset.id=r.replay;b.dataset.title=pg.dataset.title;b.setAttribute("aria-label","Play the replay");
      const im=el("img");im.src="https://i.ytimg.com/vi/"+r.replay+"/hqdefault.jpg";im.alt="";
      const pl=el("span","rp-play");pl.setAttribute("aria-hidden","true");b.append(im,pl);w.append(b);slot.append(w);}
    if(r.note)ex.append(el("p","rpage-note",r.note));
    const ls=(r.links||[]).filter(l=>/^https:\/\//.test(l.url));
    if(ls.length){const u=el("ul","rpage-links");ls.forEach(l=>{const li=el("li"),a=el("a",null,l.label||l.url);
      a.href=l.url;a.target="_blank";a.rel="noopener";li.append(a);u.append(li);});ex.append(u);}}
  function show(l){
    const pg=document.getElementById("rpage-"+l.dataset.lec);fill(pg,l.__r);
    pg.hidden=false;pg.scrollTop=0;h.classList.add("rpage-on");current={pg,l};
    pg.focus({preventScroll:true});}
  function hide(){
    if(!current)return;const {pg,l}=current;current=null;
    pg.hidden=true;h.classList.remove("rpage-on");pg.querySelector(".rpage-player").textContent="";
    const b=l.querySelector(".signup");if(b)b.focus({preventScroll:true});}
  // the pages come after this script in the document, so the click is caught
  // on the way down; it goes no further, or the lecture behind would close
  document.addEventListener("click",e=>{
    if(e.target.closest&&e.target.closest(".rpage-back")){e.stopPropagation();hide();}},true);
  addEventListener("keydown",e=>{if(e.key==="Escape"&&current)hide();});
  document.querySelectorAll(".lec[data-lec]").forEach(l=>{
    const i=l.dataset.lec,box=l.querySelector(".lec-room");if(!box||!D.rooms[i])return;
    const btn=l.querySelector(".signup.room-open"),f=box.querySelector(".room-form"),
      inp=f.querySelector("input"),go=f.querySelector("button"),err=f.querySelector(".room-err");
    const measure=()=>{if(window.__lecMeasure)window.__lecMeasure();};
    const lockOpen=()=>btn.querySelectorAll(".lk path").forEach(p=>p.setAttribute("d",OPEN));
    // a code given before, in this browser, and still good: the lecture is open
    const k=kept(i);if(k){l.__r=k;lockOpen();}
    // the error is set in the poster's layers: every layer takes the words
    const setErr=m=>{err.hidden=!m;err.querySelectorAll(".t>p").forEach(p=>p.textContent=m);};
    // the ghost: what the field holds, or its label while it holds nothing
    const wrap=inp.closest(".room-field"),ghost=wrap.querySelector(".room-ghost");
    const echo=()=>{const v=inp.value;wrap.classList.toggle("is-empty",!v);
      ghost.querySelectorAll(".rtxt").forEach(b=>b.textContent=v||"Code");};
    inp.addEventListener("input",echo);
    const set=on=>{box.hidden=!on;btn.setAttribute("aria-expanded",String(on));
      // the detail's own scroll goes back to its top, where the box is; scrollIntoView
      // would take the whole page with it
      if(on){const sc=box.closest(".scroll");if(sc)sc.scrollTop=0;inp.focus({preventScroll:true});}
      measure();};
    // locked: the click opens the password field; unlocked: it opens the page
    btn.addEventListener("click",()=>{if(l.__r)show(l);else set(box.hidden);});
    // a way out for someone who has no password: the button, or Esc in the field
    const cancel=()=>{setErr("");inp.value="";echo();set(false);btn.focus();};
    f.querySelector(".room-cancel").addEventListener("click",cancel);
    inp.addEventListener("keydown",e=>{if(e.key==="Escape"){e.stopPropagation();cancel();}});
    f.addEventListener("submit",async e=>{
      e.preventDefault();setErr("");const pw=inp.value.trim();if(!pw)return;go.disabled=true;
      try{l.__r=await unlock(i,pw);keep(i,l.__r,box.dataset.until);inp.value="";echo();set(false);
        lockOpen();show(l);}
      catch(x){setErr(x.message==="secure"?"This needs a secure (https) page.":"Invalid code.");
        inp.select();}
      go.disabled=false;});});
})();</script>'''

PLAY = ('<svg class="pl" viewBox="0 0 14 14" aria-hidden="true">'
        '<circle cx="7" cy="7" r="6.1" fill="none" stroke="currentColor" stroke-width="1.2"/>'
        '<path d="M5.5 4.3 9.9 7 5.5 9.7Z" fill="currentColor"/></svg>')
LOCK = ('<svg class="lk" viewBox="0 0 12 14" aria-hidden="true">'
        '<rect x="1" y="6" width="10" height="7.5" rx="1" fill="currentColor"/>'
        '<path d="M3.2 6V4.2a2.8 2.8 0 0 1 5.6 0V6" fill="none" stroke="currentColor" '
        'stroke-width="1.5"/></svg>')


def has_room(i):
    return bool(ROOM) and str(i) in ROOM['rooms']


def until_text(lec):
    """The last day of a lecture's replay, in words; '' when it has none."""
    if not lec.get('until'):
        return ''
    d = dt.date.fromisoformat(lec['until'])
    return f'Available until {d:%b} {d.day}, {d.year}'


def signup_html(i, lec):
    """Sign up -- or, for a lecture that has a Reading Room entry, its replay
    behind a lock. It keeps the class `signup`: the phone layout moves that
    element about and does not care what it is."""
    if has_room(i):
        return ('<button class="signup room-open" type="button" aria-expanded="false" '
                'aria-controls="room-%d">' % i
                + layers('p', 'lecs', PLAY + '<span class="u">Lecture replay</span>'
                         ' ' + LOCK
                         + (f'<span class="rexp">{until_text(lec)}</span>'
                            if until_text(lec) else '')) + '</button>')
    return (f'<a class="signup" href="{tagged(lec.get("signup", SIGNUP))}" target="_blank" '
            f'rel="noopener">'
            + layers('p', 'lecs', '<span class="u">Sign up</span> ↗') + '</a>')


def room_box(i, lec=None):
    """Where the password goes: hidden until the lock is clicked. Every word is
    set in the poster's type (layers), so it has the glow the rest has; the field
    is the one thing that cannot be, and takes the glow as a drop-shadow."""
    if not has_room(i):
        return ''
    word = lambda role, t: layers('p', role, copy_html(role, t))
    until = (lec or {}).get('until', '')
    return (f'<div class="lec-room" id="room-{i}" data-until="{until}" hidden>'
            + word('lecd', 'Enter the code you received to open lecture replay.')
            + '<form class="room-form" autocomplete="off">'
            # the field itself is clear and only keeps the caret and the keys;
            # what shows is the ghost -- its box and its text set as a chip is,
            # in the poster's layered type, so the border glows with the words
            # and the light comes in from it; ROOM_JS fills it from the field.
            # Open and Cancel are drawn the same way
            '<span class="room-field is-empty">'
            '<input type="text" name="code" autocomplete="off" autocapitalize="off" '
            'autocorrect="off" spellcheck="false" aria-label="Code">'
            '<span class="room-ghost" aria-hidden="true">'
            + layers('p', 'roomin', '<span class="rbox"><span class="rtxt">Code</span></span>') + '</span></span>'
            # Open and Cancel are one item: when the line is too short for all
            # three, the field keeps the line and the two go under it together
            '<span class="room-btns">'
            '<button type="submit" class="room-go" aria-label="Open">'
            + layers('p', 'roomgo', '<span class="rbox rfill"><span class="rtxt">Open</span></span>') + '</button>'
            '<button type="button" class="room-cancel" aria-label="Cancel">'
            + layers('p', 'roomcn', '<span class="rbox"><span class="rtxt">Cancel</span></span>') + '</button>'
            '</span>'
            '<div class="room-err" role="alert" hidden>' + layers('p', 'lecd', '') + '</div>'
            '</form></div>')


def room_pages():
    """One page per lecture that has a replay: its head, a slot for the player
    (filled by ROOM_JS once the password has opened it), and the lecture's own
    description, pictures and speakers -- what its detail holds, as plain
    markup. None of that is secret; the video is, and it is not here."""
    out = []
    for i, lec in enumerate(LECTURES):
        if not has_room(i):
            continue
        e = lambda t: html.escape(t, quote=True)
        pics = lec_pics(lec)
        sps = ''
        for sp in lec.get('speakers', []):
            face = sp.get('face') and lec_img(sp['face'], size=LEC_FACE_MAX, **{'class': 'face'})
            sps += ('<div class="rpage-sp">' + (face[0] if face else '<span></span>')
                    + '<div class="bio">' + copy_html('lecbio', sp.get('bio', '')) + '</div></div>')
        title = f"{lec['who']} — {lec['what']}"
        out.append(
            f'<section class="rpage" id="rpage-{i}" role="dialog" aria-modal="true" '
            f'aria-label="Lecture replay" data-title="{e(title)}" tabindex="-1" hidden>'
            '<div class="rpage-bar"><button class="rpage-back" type="button">'
            '← Return to home</button></div>'
            '<article class="rpage-in">'
            # the head is the lecture block's own, in its order: date and time,
            # who, the title, and the language as a chip
            '<header class="rpage-head">'
            f'<p class="rpage-d">{"<br>".join(e(x) for x in [lec["when"]] + lec.get("time", TIME).split(chr(10)))}</p>'
            f'<p class="rpage-w">{e(lec["who"])}</p>'
            f'<h1 class="rpage-t">{e(lec["what"])}</h1>'
            f'<p class="rpage-chips"><span class="rpage-chip">{e(lec["lang"])}</span></p>'
            + (f'<p class="rpage-exp">{until_text(lec)}</p>' if until_text(lec) else '')
            + '</header>'
            '<div class="rpage-player"></div><div class="rpage-extra"></div>'
            f'<div class="rpage-about">{copy_html("lecb", lec["about"])}</div>'
            + ('<div class="rpage-pics">' + ''.join(
                '<figure>' + t + (f'<figcaption class="rpage-cap">{copy_html("leccap", c)}</figcaption>'
                                  if c else '') + '</figure>' for t, c in pics) + '</div>'
               if pics else '')
            + (f'<p class="rpage-cap rpage-cap-all">{copy_html("leccap", lec["pics_cap"])}</p>'
               if pics and lec.get('pics_cap') else '')
            + (f'<div class="rpage-sps">{sps}</div>' if sps else '')
            + '</article></section>')
    return '\n'.join(out)


def lec_pics(lec):
    """[(img markup, caption or None)] for the lecture's pictures that exist;
    a caption stays with its picture when an earlier file is missing."""
    caps = lec.get('pic_caps', [])
    out = []
    for k, n in enumerate(lec.get('pics', [])):
        p = lec_img(n)
        if p:
            out.append((p[0], caps[k] if k < len(caps) else None))
    return out


def lec_extra(lec):
    """The pictures and the speakers, under the description."""
    out = ''
    pics = lec_pics(lec)
    if pics:
        out += '<div class="lec-pics">' + ''.join(
            '<figure class="lec-fig">' + t
            + (layers('p', 'leccap', copy_html('leccap', c)) if c else '') + '</figure>'
            for t, c in pics) + '</div>'
        if lec.get('pics_cap'):
            out += ('<div class="lec-pics-cap">'
                    + layers('p', 'leccap', copy_html('leccap', lec['pics_cap'])) + '</div>')
    # One chip over the lot -- Speaker, or Speakers when there are two -- on
    # the first bio, as the Intro's is on the description.
    sps = lec.get('speakers', [])
    for k, sp in enumerate(sps):
        # `face_w` is optional: the portrait's width as a % of the measure (50 by default)
        fw = {'style': f"width:{sp['face_w']}%"} if sp.get('face_w') else {}
        face = sp.get('face') and lec_img(sp['face'], size=LEC_FACE_MAX, **{'class': 'face'}, **fw)
        chip = ('[Speakers]\n' if len(sps) > 1 else '[Speaker]\n') if k == 0 else ''
        out += ('<div class="lec-sp">'
                + layers('div', 'lecbio', copy_html('lecbio', chip + sp.get('bio', '')))
                + (face[0] if face else '') + '</div>')
    return out


def cues():
    """The hints. They stay up: a spine's "scroll & tap/click to explore" at
    its foot, and a "scroll to see more" at the foot of whatever else scrolls
    -- the information's panel on a phone, the written column beside the
    spine, and an open lecture (that one lives in each block: cue_lec()).
    Each goes only while what it points at is scrolled to its end (.end).
    Which show at which width is CSS."""
    cue = lambda cls, text: (f'<div class="cue {cls}" aria-hidden="true">'
                             + layers('p', 'cue', copy_html('cue', text)) + '</div>')
    return (cue('cue-tap cue-soft', 'scroll & tap to explore\n\u2193')
            + cue('cue-click cue-soft', 'scroll & click to explore\n\u2193')
            + cue('cue-more cue-foot', 'scroll to see more\n\u2193')
            + cue('cue-col cue-foot', 'scroll to see more\n\u2193')
            # .end on a "see more" whose box is at its end, or has no more
            # than fits; checked as each scrolls, on resize and load, and by
            # the lecture script whenever a block opens (window.__cues).
            # ?nocues takes them all off, for a recording; ?clean does that
            # and takes the Chinese-introduction link off as well.
            + '<script>if(/[?&](nocues|clean)\\b/.test(location.search))'
            'document.documentElement.classList.add("nocues");'
            'if(/[?&]clean\\b/.test(location.search))'
            'document.documentElement.classList.add("clean");'
            'if(/[?&]hidecursor\\b/.test(location.search))'
            'document.documentElement.classList.add("hidecursor");'
            'if(/[?&]hidenumbers\\b/.test(location.search))'
            'document.documentElement.classList.add("hidenumbers");'
            'if(/[?&]onlyspine\\b/.test(location.search))'
            'document.documentElement.classList.add("onlyspine","nocues");'
            'addEventListener("DOMContentLoaded",()=>{'
            'const end=(c,sc)=>{if(c&&sc)c.classList.toggle("end",'
            'sc.scrollHeight-sc.clientHeight-sc.scrollTop<4);};'
            'const info=document.querySelector(".poster .info"),col=document.querySelector(".poster>.foot");'
            'const fixed=[[document.querySelector(".cue-more"),info],[document.querySelector(".cue-col"),col]];'
            'const lecSc=l=>l.__body||l.querySelector(".scroll");'
            'const lecCue=l=>l.querySelector(":scope>.cue-lec");'
            # the spine's: the page beside the spine, main on a phone
            f'const main=document.getElementById("content"),narrow=matchMedia("(max-width:{NARROW}px)");'
            'const spineCues=[document.querySelector(".cue-tap"),document.querySelector(".cue-click")];'
            # In the calendar the end is the last row on screen, not the end of the
            # page: the page runs on past it by the room the open panel needs.
            'const spine=()=>{const sc=narrow.matches?main:document.scrollingElement;'
            'const cal=document.documentElement.classList.contains("sched-on")&&document.querySelector(".sched-grid");'
            'spineCues.forEach(c=>{if(!c)return;if(cal)c.classList.toggle("end",'
            'cal.getBoundingClientRect().bottom<=c.getBoundingClientRect().bottom+40);else end(c,sc);});};'
            'addEventListener("scroll",spine,{passive:true});if(main)main.addEventListener("scroll",spine,{passive:true});'
            'const all=()=>{spine();fixed.forEach(([c,sc])=>end(c,sc));'
            'document.querySelectorAll(".lec.open").forEach(l=>end(lecCue(l),lecSc(l)));};'
            'fixed.forEach(([c,sc])=>{if(sc)sc.addEventListener("scroll",()=>end(c,sc),{passive:true});});'
            'document.addEventListener("scroll",e=>{const l=e.target.closest&&e.target.closest(".lec");'
            'if(l)end(lecCue(l),lecSc(l));},{capture:true,passive:true});'
            'addEventListener("resize",all);addEventListener("load",all);'
            'if(document.fonts)document.fonts.ready.then(all);'
            'window.__cues=()=>requestAnimationFrame(all);all();});</script>')


def cue_lec():
    """An open lecture's "see more", at the foot of its block."""
    return ('<div class="cue cue-lec cue-foot" aria-hidden="true">'
            + layers('p', 'cue', copy_html('cue', 'scroll to see more\n\u2193')) + '</div>')


def lectures_html():
    """One block per segment, parked at the middle of its own segment's band.

    spine.py records each segment's extent in viewBox units, so the block is
    placed as a fraction of the spine's height and follows it through every
    size the spine takes. Nothing here says when a block is seen — that is the
    .lec rules and the script, so the copy and the choreography stay apart."""
    height = float(re.search(r'viewBox="0 0 [\d.]+ ([\d.]+)"', SPINE).group(1))
    width = float(re.search(r'viewBox="0 0 ([\d.]+) ', SPINE).group(1))
    cx = float(re.search(r'<svg data-cx="([\d.]+)"', SPINE).group(1)) / width
    bands = [float(m) for m in re.findall(
        r'<g class="seg"[^>]*data-cy="([\d.]+)"', SPINE)]
    out = []
    for i, lec in enumerate(LECTURES[:len(bands)]):
        # Both the number and the block hang off the segment's centre of mass,
        # which spine.py works out -- the middle of the box is not where a
        # tapering vertebra looks like its middle. The number's x is the whole
        # drawing's centre, one line for all eight, not each segment's own.
        cy = bands[i] / height
        out.append(layers('p', 'lecno', f'{i + 1:02d}', **{
            'data-lec': i, 'style': f'--nx:{cx:.4f};--ny:{cy:.4f}'}))
        # A hover is worth the four things that tell you which lecture this is;
        # everything else waits inside .more, which only an open segment shows.
        # The number is not here — it sits on the segment, up in its own corner.
        out.append(
            f'<div class="lec" data-lec="{i}" style="--y:{cy:.4f}">'
            + layers('p', 'lecd', copy_html('lecd', lec['when'] + '\n'
                                            + lec.get('time', TIME)))
            + layers('p', 'lecw', copy_html('lecw', lec['who']))
            + layers('p', 'lect', copy_html('lect', lec['what']))
            # the language is a chip, and Sign Up comes straight under it: both
            # stay put while what is below them scrolls
            + '<div class="more"><div class="more-in">'
            + layers('div', 'lecl', copy_html('lecl', f"[{lec['lang']}]"))
            + signup_html(i, lec)
            # the code field sits with the button, outside what scrolls
            + room_box(i, lec)
            + '<div class="scroll">'
            + lec_replay(lec)
            + layers('div', 'lecb', copy_html('lecb', lec['about']))
            + lec_extra(lec)
            + '</div>'
            + '</div></div>'
            # the same five layers as every other word, so it glows as they do
            + cue_lec()
            + '<button class="lec-close" type="button" aria-label="Close">'
            + layers('span', 'lecx', '\u00d7') + '</button>'
            + '</div>')
    if ROOM or any(l.get('replay') for l in LECTURES[:len(bands)]):
        out.append(REPLAY_JS)
    if ROOM:
        out.append(f'<script type="application/json" id="room-data">{json.dumps(ROOM)}</script>')
        out.append(ROOM_JS)
    return '\n'.join(out)


TOOLS_CSS = '.tools{position:fixed;right:0;top:0;bottom:0;z-index:200;width:272px;overflow:auto;\n    background:#141614;color:#ECEEE9;font:11px/1.4 var(--font-sans);letter-spacing:.04em;\n    padding-bottom:18px;display:none}\n  .tools.on{display:block}\n  html.has-tools{--tools:272px}\n  .tools h3{margin:0;padding:8px 12px;font-size:10px;font-weight:600;letter-spacing:.14em;\n    text-transform:uppercase;background:#1D201D;color:#9BA39A;position:sticky;top:0}\n  .tools section{padding:7px 12px;border-bottom:1px solid #2A2E2A;display:grid;gap:5px}\n  .tools .f{display:grid;grid-template-columns:1fr 4.4em;gap:7px;align-items:center}\n  .tools label{color:#C8D4C2}\n  .tools input,.tools select{background:#0D0F0D;border:1px solid #2A2E2A;color:#ECEEE9;\n    font:inherit;padding:3px 4px;border-radius:3px;width:100%}\n  .tools input[type=number]{text-align:right}\n  .tools input[type=range]{grid-column:1/-1;accent-color:#C8D4C2;padding:0;border:0}\n  .tools textarea{width:100%;height:220px;background:#0D0F0D;color:#C8D4C2;\n    border:1px solid #2A2E2A;border-radius:3px;font:10px/1.45 ui-monospace,Menlo,monospace;\n    padding:6px;resize:vertical}\n  .tools .hint{color:#6E766C;font-size:9.5px;line-height:1.35}'


PANEL_JS = '(function(){\n  if(!/[?&]tools/.test(location.search)) return;\n  const D = __DATA__;\n  D.all = Object.assign({}, D.roles, D.text);\n  D.order = Object.keys(D.all);\n\n  // The same rule as steps()/types() in build.py: every text step is the base\n  // resized, and only tracking and leading are walked with the size. Kept in\n  // step with it by hand — if the rule there changes, it changes here.\n  function derive() {\n    D.steps = {mark: D.markStep};\n    D.type = {mark: D.markType};\n    D.back = {mark: back(D.markBack)};\n    Object.entries(D.sizes).forEach(([n, size]) => {\n      const d = Math.min(size[0], D.walkStop) - D.baseSize;\n      D.steps[n] = {size, soft: D.base.soft, glow: D.base.glow,\n                    bloom: D.base.bloom, solid: D.base.solid};\n      D.type[n] = {weight: D.base.weight,\n                   ls: +(D.base.ls - D.track * d).toFixed(4),\n                   lh: +(D.base.lh - D.lead * d).toFixed(3)};\n      D.back[n] = back(D.baseBack);\n    });\n  }\n  // the backlight\'s opacities are its own; its colour is the page\'s\n  const back = b => Object.assign({}, b, {slab: [D.blc, b.slab], glow: [D.blc, b.glow]});\n  derive();\n  const redraw = () => { derive(); apply(); Object.keys(D.steps).forEach(paintBack); dump(); };\n  const panel = document.getElementById(\'tools\');\n  panel.classList.add(\'on\');\n  document.documentElement.classList.add(\'has-tools\');\n\n  const $ = (t, a = {}, kids = []) => {\n    const el = document.createElement(t);\n    for (const k in a) k === \'text\' ? el.textContent = a[k] : el.setAttribute(k, a[k]);\n    kids.forEach(c => el.appendChild(c));\n    return el;\n  };\n  const field = (box, label, input) => {\n    box.appendChild($(\'div\', {class: \'f\'}, [$(\'label\', {text: label}), input]));\n    return input;\n  };\n  const num = (v, min, max, step) => $(\'input\', {type: \'number\', value: v, min, max, step});\n  const slider = (box, v, min, max, step) => {\n    const r = $(\'input\', {type: \'range\', min, max, step, value: v});\n    box.appendChild(r); return r;\n  };\n  const colour = (v, onset) => {\n    const el = $(\'input\', {type: \'color\', value: v});\n    el.oninput = e => onset(e.target.value);\n    return el;\n  };\n\n  // The backlight is one SVG filter per step, built by build.py and not\n  // rebuildable from here -- but every number in it lives on an attribute that\n  // takes a new value in place: a morphology radius, two deviations, a matrix\n  // and two floods. Only `stack` needs nodes added or removed. The radii are in\n  // em of the step\'s own size, so each of a step\'s two filters (poster, and the\n  // small-screen one) is painted from its own font size.\n  function paintBack(name) {\n    const b = D.back[name], st = D.steps[name];\n    [[st.size[0], \'bl-\' + name], [st.size[1], \'bl-\' + name + \'-s\']].forEach(([fs, id]) => {\n      const f = document.getElementById(id);\n      if (!f) return;\n      const q = k => f.querySelector(\'[data-bl="\' + k + \'"]\');\n      q(\'dilate\').setAttribute(\'radius\', (b.dilate * fs).toFixed(2));\n      q(\'merge\').setAttribute(\'stdDeviation\', (b.merge * fs).toFixed(2));\n      q(\'halo\').setAttribute(\'stdDeviation\', (b.halo * fs).toFixed(2));\n      q(\'hard\').setAttribute(\'values\',\n        \'0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 \' + b.hard + \' \' + (-b.hard / 2));\n      [\'slab\', \'glow\'].forEach(k => {\n        q(k).setAttribute(\'flood-color\', b[k][0]);\n        q(k).setAttribute(\'flood-opacity\', b[k][1]);\n      });\n      // same curve as stack_table() in build.py\n      const n = Math.max(1, Math.round(b.stack)), S = 64, v = [];\n      for (let k = 0; k <= S; k++) v.push((1 - Math.pow(1 - k / S, n)).toFixed(4));\n      q(\'stack\').firstElementChild.setAttribute(\'tableValues\', v.join(\' \'));\n    });\n  }\n\n  const pick = (v, opts) => {\n    const sel = $(\'select\');\n    opts.forEach(o => {\n      const opt = $(\'option\', {value: o});\n      opt.textContent = o;\n      if (o === v) opt.selected = true;\n      sel.appendChild(opt);\n    });\n    return sel;\n  };\n\n  // The same rule as copy_html in build.py: a blank line starts a paragraph, a\n  // single newline is a break, and only the div-wrapped roles take paragraphs.\n  function copyHtml(role, text) {\n    const esc = t => t.replace(/&/g, \'&amp;\').replace(/</g, \'&lt;\').replace(/>/g, \'&gt;\');\n    const paras = text.trim().split(/\\n\\s*\\n/).filter(p => p.trim());\n    const link = t => t.replace(/\\[\\[(.+?)\\]\\]/g, (_, x) =>\n      \'<a href="\' + (D.links[x] || \'#\') + \'" target="_blank" rel="noopener">\' + x + \'</a>\');\n    const em = t => t.replace(/\\*([^*]+)\\*/g, \'<em>$1</em>\');\n    const br = p => p.split(\'\\n\').map(l => em(link(esc(l)))).join(\'<br>\');\n    const para = p => { const t = p.trim(), n = t.indexOf(\'\\n\');\n      const w = t.match(/^\\[([^\\[\\]]+)\\]$/);\n      if (w) return \'<p class="chip"><span>\' + br(w[1]) + \'</span></p>\';\n      const head = n < 0 ? t : t.slice(0, n), rest = n < 0 ? \'\' : t.slice(n + 1);\n      const m = head.trim().match(/^\\[([^\\[\\]]+)\\]$/);\n      return m ? \'<p class="chip"><span>\' + esc(m[1]) + \'</span></p>\'\n                 + (rest.trim() ? \'<p>\' + br(rest) + \'</p>\' : \'\')\n               : \'<p>\' + br(p) + \'</p>\'; };\n    return D.tag[role] === \'div\'\n      ? paras.map(para).join(\'\')\n      : paras.map(br).join(\'<br>\');\n  }\n  function setCopy(role) {\n    const el = document.querySelector(\'.t-\' + role);\n    if (!el) return;\n    const html = copyHtml(role, D.copy[role]);\n    [...el.children].forEach(layer => layer.innerHTML = html);\n  }\n\n  // The one place a role\'s numbers reach the page. Corners are re-filled in the\n  // declared order so moving one role never reshuffles the others.\n  function apply() {\n    D.order.forEach(role => {\n      const r = D.all[role], st = D.steps[r.step], c = D.sets[r.set];\n      document.querySelectorAll(\'.t-\' + role).forEach(el => {\n      const s = el.style;\n      s.setProperty(\'--fs\', st.size[0] + \'px\');\n      s.setProperty(\'--soft\', st.soft + \'px\');\n      s.setProperty(\'--solid\', st.solid == null ? 1 : st.solid);\n      s.setProperty(\'--glowR\', st.glow + \'em\');\n      s.setProperty(\'--bloomR\', st.bloom + \'px\');\n      s.setProperty(\'--slabF\', \'url(#bl-\' + r.step + \')\');\n      // 字重、字距、行距属于字号档，不属于角色——换档要整套跟过去\n      const ty = D.type[r.step] || {};\n      s.setProperty(\'--w\', ty.weight);\n      s.setProperty(\'--ls\', (r.ls ?? ty.ls) + \'em\');\n      s.setProperty(\'--lh\', r.lh ?? ty.lh);\n      s.setProperty(\'--ink\', c.ink);\n      s.setProperty(\'--glow\', c.glow);\n      s.setProperty(\'--bloom\', c.bloom);\n      s.setProperty(\'--gap\', (r.gap || 0) + \'px\');\n      s.setProperty(\'--maxw\', r.width ? r.width + \'ch\' : \'var(--fit)\');\n      });\n    });\n    // spacing and size both move the detail\'s height, and the reveal animates\n    // to a number that was measured before this edit\n    if (window.__lecMeasure) window.__lecMeasure();\n    D.corners.forEach(corner => {\n      const box = document.querySelector(\'.\' + corner);\n      if (!box) return;\n      Object.keys(D.roles).filter(role => D.roles[role].at === corner)\n             .forEach(role => { const b = D.roles[role].box;\n               (b && box.querySelector(\'.\' + b) || box)\n                 .appendChild(document.querySelector(\'.t-\' + role)); });\n    });\n  }\n\n  Object.entries(D.all).forEach(([role, r]) => {\n    const pinned = role in D.roles;\n    panel.appendChild($(\'h3\', {text: role + (pinned ? \'\' : \' · 讲座\')}));\n    const box = $(\'section\');\n    panel.appendChild(box);\n\n    field(box, \'字号档\', pick(r.step, Object.keys(D.steps)))\n      .onchange = e => { r.step = e.target.value; apply(); dump(); };\n    if (pinned) field(box, \'位置\', pick(r.at, D.corners))\n      .onchange = e => { r.at = e.target.value; apply(); dump(); };\n    field(box, \'配色\', pick(r.set, Object.keys(D.sets)))\n      .onchange = e => { r.set = e.target.value; apply(); dump(); };\n\n    const g = field(box, \'上方间距 px\', num(r.gap || 0, 0, 160, 2));\n    const gr = slider(box, r.gap || 0, 0, 160, 2);\n    const setGap = v => { r.gap = +v; g.value = v; gr.value = v; apply(); dump(); };\n    g.oninput = e => setGap(e.target.value);\n    gr.oninput = e => setGap(e.target.value);\n\n    if (role in D.copy) {\n      box.appendChild($(\'div\', {class: \'hint\', text: \'文案：空行分段，单个换行是换行\'}));\n      const ta = document.createElement(\'textarea\');\n      ta.value = D.copy[role];\n      ta.rows = role === \'desc\' ? 8 : 4;\n      ta.spellcheck = false;\n      ta.style.cssText = \'height:auto;font:10px/1.5 var(--font-sans)\';\n      box.appendChild(ta);\n      ta.oninput = () => { D.copy[role] = ta.value; setCopy(role); dump(); };\n    }\n\n    const w = field(box, \'宽度 ch · 0=不限\', num(r.width || 0, 0, 90, 1));\n    const wr = slider(box, r.width || 0, 0, 90, 1);\n    const setW = v => { r.width = +v; w.value = v; wr.value = v; apply(); dump(); };\n    w.oninput = e => setW(e.target.value);\n    wr.oninput = e => setW(e.target.value);\n  });\n\n  // A step is shared by every role that names it, so these move type all over\n  // the poster at once. soft is the blur on the ink layer -- the one that\n  // decides whether small type is legible -- and glow and bloom are the haze\n  // around it. The slab filter is built at build time from `size`, so changing\n  // size here moves the type without moving its silhouette: rebuild to see it.\n  // One section, not one per step: the ramp has a single hand-set size in it.\n  {\n    panel.appendChild($(\'h3\', {text: \'基准 t\' + D.baseSize}));\n    const box = $(\'section\');\n    panel.appendChild(box);\n    const knob = (label, min, max, step, read, write) => {\n      const n = field(box, label, num(read(), min, max, step));\n      const r = slider(box, read(), min, max, step);\n      const set = v => { write(+v); n.value = v; r.value = v; redraw(); };\n      n.oninput = e => set(e.target.value);\n      r.oninput = e => set(e.target.value);\n    };\n    const B = D.base;\n    knob(\'字距 em · ls\', -.12, .3, .005, () => B.ls, v => B.ls = v);\n    knob(\'行距 · lh\', .6, 2, .01, () => B.lh, v => B.lh = v);\n    knob(\'字重\', 100, 700, 50, () => B.weight, v => B.weight = v);\n    knob(\'模糊 px · soft\', 0, 4, .02, () => B.soft, v => B.soft = v);\n    knob(\'实心度 · solid\', 0, 1, .02, () => B.solid, v => B.solid = v);\n    knob(\'内发光 em · glow\', 0, 3, .01, () => B.glow, v => B.glow = v);\n    knob(\'外发光 px · bloom\', 0, 40, .1, () => B.bloom, v => B.bloom = v);\n    box.appendChild($(\'div\', {class: \'hint\', text:\n      \'其余字号由此算出。下面两个是阶梯的斜率：每大 1px，字距和行距各收回多少。\'}));\n    knob(\'字距斜率 · TRACK\', 0, .04, .0005, () => D.track, v => D.track = v);\n    knob(\'行距斜率 · LEAD\', 0, .06, .0005, () => D.lead, v => D.lead = v);\n  }\n\n  // The backlight. Radii in em, so the base\'s numbers are the whole ramp.\n  [[\'基准 背光\', D.baseBack], [\'mark 背光\', D.markBack]].forEach(([title, b]) => {\n    panel.appendChild($(\'h3\', {text: title}));\n    const box = $(\'section\');\n    panel.appendChild(box);\n    const knob = (label, min, max, step, read, write) => {\n      const n = field(box, label, num(read(), min, max, step));\n      const r = slider(box, read(), min, max, step);\n      const set = v => { write(+v); n.value = v; r.value = v; redraw(); };\n      n.oninput = e => set(e.target.value);\n      r.oninput = e => set(e.target.value);\n    };\n    knob(\'实色不透明\', 0, 1, .02, () => b.slab, v => b.slab = v);\n    knob(\'晕色不透明\', 0, 1, .02, () => b.glow, v => b.glow = v);\n    knob(\'外扩 em · dilate\', 0, .4, .005, () => b.dilate, v => b.dilate = v);\n    knob(\'合并 em · merge\', 0, .3, .005, () => b.merge, v => b.merge = v);\n    knob(\'晕开 em · halo\', 0, .8, .005, () => b.halo, v => b.halo = v);\n    knob(\'叠加次数 · stack\', 1, 24, 1, () => b.stack, v => b.stack = v);\n    knob(\'切边硬度 · hard\', .5, 12, .1, () => b.hard, v => b.hard = v);\n  });\n\n  // ONE colour, for every backlight on the page. Per-step would only ever\n  // produce four shades of almost-the-same-yellow lit side by side.\n  {\n    panel.appendChild($(\'h3\', {text: \'背光颜色 · 全局\'}));\n    const box = $(\'section\');\n    panel.appendChild(box);\n    field(box, \'颜色\', colour(D.blc, v => { D.blc = v; redraw(); }));\n    box.appendChild($(\'div\', {class: \'hint\', text:\n      \'整页所有背光共用这一个颜色。浓淡分别在上面两节的不透明度里调。\'}));\n  }\n\n  {\n    panel.appendChild($(\'h3\', {text: \'mark · 字号档\'}));\n    const box = $(\'section\');\n    panel.appendChild(box);\n    const knob = (label, min, max, step, read, write) => {\n      const n = field(box, label, num(read(), min, max, step));\n      const r = slider(box, read(), min, max, step);\n      const set = v => { write(+v); n.value = v; r.value = v; redraw(); };\n      n.oninput = e => set(e.target.value);\n      r.oninput = e => set(e.target.value);\n    };\n    const S = D.markStep, T = D.markType;\n    knob(\'字号 px\', 8, 200, .5, () => S.size[0], v => S.size[0] = v);\n    knob(\'字距 em · ls\', -.12, .3, .005, () => T.ls, v => T.ls = v);\n    knob(\'行距 · lh\', .6, 2, .01, () => T.lh, v => T.lh = v);\n    knob(\'字重\', 100, 700, 50, () => T.weight, v => T.weight = v);\n    knob(\'模糊 px · soft\', 0, 4, .02, () => S.soft, v => S.soft = v);\n    knob(\'实心度 · solid\', 0, 1, .02, () => S.solid, v => S.solid = v);\n    knob(\'内发光 em · glow\', 0, 3, .01, () => S.glow, v => S.glow = v);\n    knob(\'外发光 px · bloom\', 0, 40, .1, () => S.bloom, v => S.bloom = v);\n  }\n\n  // The two gaps that belong to the lecture blocks rather than to any one role.\n  panel.appendChild($(\'h3\', {text: \'讲座间距\'}));\n  {\n    const box = $(\'section\');\n    panel.appendChild(box);\n    const lecs = document.querySelector(\'.lecs\');\n    const pxKnob = (label, prop, min, max, step) => {\n      const cur = parseFloat(getComputedStyle(lecs).getPropertyValue(prop)) || 0;\n      const n = field(box, label, num(cur, min, max, step));\n      const r = slider(box, cur, min, max, step);\n      const set = v => { lecs.style.setProperty(prop, v + \'px\'); n.value = v; r.value = v; dump(); };\n      n.oninput = e => set(e.target.value);\n      r.oninput = e => set(e.target.value);\n    };\n    pxKnob(\'行距 --lec-lead\', \'--lec-lead\', 0, 60, 1);\n    pxKnob(\'离脊柱 --lec-gap\', \'--lec-gap\', 0, 200, 2);\n  }\n\n  panel.appendChild($(\'h3\', {text: \'页边距\'}));\n  {\n    const box = $(\'section\');\n    panel.appendChild(box);\n    const cur = parseInt(getComputedStyle(document.documentElement).getPropertyValue(\'--pad\'));\n    const p = field(box, \'--pad px\', num(cur, 8, 96, 2));\n    const pr = slider(box, cur, 8, 96, 2);\n    const setPad = v => {\n      document.documentElement.style.setProperty(\'--pad\', v + \'px\');\n      p.value = v; pr.value = v; dump();\n    };\n    p.oninput = e => setPad(e.target.value);\n    pr.oninput = e => setPad(e.target.value);\n  }\n\n  panel.appendChild($(\'h3\', {text: \'导出 · 贴回 build.py\'}));\n  const out = $(\'textarea\', {readonly: \'\', spellcheck: \'false\'});\n  {\n    const box = $(\'section\');\n    panel.appendChild(box);\n    box.appendChild(out);\n    box.appendChild($(\'div\', {class: \'hint\', text:\n      \'面板只改这一页，刷新就回到 build.py 里的值。\' +\n      \'导出的是手调的那些数，不是它们算出来的阶梯。\'}));\n  }\n\n  function dump() {\n    const q = s => "\'" + s + "\'";\n    const row = (role, withAt) => {\n      const r = D.all[role];\n      const bits = [];\n      if (withAt) bits.push(\'at=\' + q(r.at));\n      bits.push(\'step=\' + q(r.step), \'set=\' + q(r.set));\n      if (r.gap) bits.push(\'gap=\' + r.gap);\n      if (r.width) bits.push(\'width=\' + r.width);\n      if (r.ls != null) bits.push(\'ls=\' + r.ls);\n      if (r.lh != null) bits.push(\'lh=\' + r.lh);\n      return \'    \' + role + \'=dict(\' + bits.join(\', \') + \'),\';\n    };\n    const py = s => "\'" + s.replace(/\\\\/g, \'\\\\\\\\\').replace(/\'/g, "\\\\\'")\n      .replace(/\\n/g, \'\\\\n\') + "\'";\n    const copy = Object.keys(D.copy).map(k => \'    \' + k + \'=\' + py(D.copy[k]) + \',\');\n    // Only the hand-set numbers come back out. The ramp is a rule, and printing\n    // the five sizes it produces would invite pasting them back as five tables.\n    const B = D.base, S = D.markStep, T = D.markType;\n    const dict = (name, pairs) => name + \' = dict(\' + pairs.join(\', \') + \')\';\n    const bk = (name, b) => dict(name, [\'dilate=\' + b.dilate, \'merge=\' + b.merge,\n      \'hard=\' + b.hard, \'halo=\' + b.halo, \'stack=\' + Math.round(b.stack),\n      \'slab=\' + b.slab, \'glow=\' + b.glow]);\n    const lecs = getComputedStyle(document.querySelector(\'.lecs\'));\n    out.value =\n        dict(\'BASE\', [\'soft=\' + B.soft, \'glow=\' + B.glow, \'bloom=\' + B.bloom,\n                      \'solid=\' + B.solid, \'weight=\' + B.weight,\n                      \'ls=\' + B.ls, \'lh=\' + B.lh]) + \'\\n\'\n      + \'TRACK = \' + D.track + \'\\n\'\n      + \'LEAD = \' + D.lead + \'\\n\\n\'\n      + dict(\'MARK_STEP\', [\'size=(\' + S.size[0] + \', \' + S.size[1] + \')\',\n                           \'soft=\' + S.soft, \'glow=\' + S.glow, \'bloom=\' + S.bloom,\n                           \'solid=\' + S.solid]) + \'\\n\'\n      + dict(\'MARK_TYPE\', [\'weight=\' + T.weight, \'ls=\' + T.ls, \'lh=\' + T.lh]) + \'\\n\\n\'\n      + "BACKLIGHT_COLOUR = \'" + D.blc + "\'\\n"\n      + bk(\'BASE_BACK\', D.baseBack) + \'\\n\'\n      + bk(\'MARK_BACK\', D.markBack) + \'\\n\\n\'\n      + \'ROLES = dict(\\n\' + Object.keys(D.roles).map(r => row(r, true)).join(\'\\n\') + \'\\n)\\n\\n\'\n      + \'TEXT = dict(\\n\' + Object.keys(D.text).map(r => row(r, false)).join(\'\\n\') + \'\\n)\\n\\n\'\n      + \'COPY = dict(\\n\' + copy.join(\'\\n\') + \'\\n)\\n\\n\'\n      + \'--pad: \' + getComputedStyle(document.documentElement).getPropertyValue(\'--pad\').trim()\n      + \'\\n--lec-lead: \' + lecs.getPropertyValue(\'--lec-lead\').trim()\n      + \'\\n--lec-gap: \' + lecs.getPropertyValue(\'--lec-gap\').trim();\n  }\n\n  apply(); dump();\n})();\n'


# ---------------------------------------------------------------------------
# The calendar view: the same eight lectures as the spine, laid out as a
# week-by-week calendar in the spine's own place. The link in the top right
# swaps one for the other (html.sched-on); a click on a card opens the same
# block a click on a segment does, in the column on the right. Rows are
# weeks, Monday to Sunday, built from the dates in LECTURES -- a new lecture
# is a row, not a new rule. There is no hover here: a card is a button.
SCHED_YEAR = 2026
SCHED_DAYS = ('SAT', 'SUN')


def sched_who(who):
    """The speaker line of a card: Latin names only, and a parenthesis (the
    guest moderator) set smaller under them."""
    esc = lambda t: t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    who = re.sub(r'[㐀-鿿]+\s*', '', who).strip()
    m = re.match(r'^(.*?)\s*(\(.*\))$', who)
    name, rest = (m.group(1), m.group(2)) if m else (who, '')
    # The name is broken here, not by the browser: words are packed onto lines
    # of at most 13 characters, and a line is never broken inside a word, so a
    # long surname is a line of its own and nothing is clipped at the card's edge.
    lines, cur = [], ''
    for w in name.split():
        if cur and len(cur) + 1 + len(w) > 13:
            lines.append(cur)
            cur = w
        else:
            cur = f'{cur} {w}'.strip()
    lines.append(cur)
    return '<br>'.join(esc(l) for l in lines) + (f' <small>{esc(rest)}</small>' if rest else '')


# An empty week's height as a fraction of a card's (the cards are 3:2, so 3 / (2 * this)
# wide-to-tall below).
EMPTY_ROW = .3


def schedule_html():
    import datetime as dt
    esc = lambda t: t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    days = []
    for i, lec in enumerate(LECTURES):
        d = dt.datetime.strptime(f"{lec['when']} {SCHED_YEAR}", '%b %d %Y').date()
        days.append((d, i, lec))
    first = min(d for d, _, _ in days)
    last = max(d for d, _, _ in days)
    week = first - dt.timedelta(days=first.weekday())
    rows = []
    empty = 0
    while week <= last:
        cells = []
        for k in (5, 6):
            day = week + dt.timedelta(days=k)
            hit = next(((i, l) for d, i, l in days if d == day), None)
            if hit is None:
                cells.append('<div class="sd"></div>')
                continue
            i, lec = hit
            # the card's picture: the lecture's own `cover` if it names one,
            # else its first picture; a file that is not there is passed over
            names = [lec['cover']] if lec.get('cover') else lec.get('pics', [])
            pic = next((p for p in (lec_img(n, **{'class': 'sc-img'}) for n in names) if p), None)
            cells.append(
                f'<button class="sd sc" type="button" data-lec="{i}">'
                + (pic[0] if pic else '')
                + f'<span class="sc-d">{day.month}.{day.day:02d}</span>'
                + f'<span class="sc-w">{sched_who(lec["who"])}</span>'
                + f'<span class="sc-t">{esc(lec["what"])}</span></button>')
        # a week with no lecture is a thin row, not a blank card
        if all(c == '<div class="sd"></div>' for c in cells):
            cells = ['<div class="sd e"></div>'] * 2
            empty += 1
        rows.append(''.join(cells))
        week += dt.timedelta(days=7)
    head = ''.join(layers('span', 'schedh', n) for n in SCHED_DAYS)
    return (f'<section class="sched" aria-label="Calendar view" style="--rows:{len(rows) - empty * (1 - EMPTY_ROW):g}">'
            f'<div class="sched-head" aria-hidden="true">{head}</div>'
            f'<div class="sched-grid">{"".join(rows)}</div>'
            '</section>\n')


def view_html():
    """The switch between the two ways in, top centre: Spine / Calendar. The
    drawn pill is type, set in the five layers like a chip, so its line takes
    the glow the words do; the two buttons over it are only the hit areas."""
    pill = ('<span class="tg"><span class="tg-o">Spine</span>'
            '<span class="tg-o">Calendar</span><span class="tg-ring"></span></span>')
    b = lambda k, t, side: (f'<button class="view-b view-{side}" type="button" '
                            f'data-view="{k}" aria-label="{t}"></button>')
    return ('<div class="view" role="group" aria-label="View">'
            + layers('span', 'viewt', pill, **{'aria-hidden': 'true'})
            + b('spine', 'Spine', 'l') + b('sched', 'Calendar', 'r') + '</div>\n'
            '<script>(function(){\n'
            '  const h=document.documentElement,bs=[...document.querySelectorAll(".view-b")];\n'
            '  const show=on=>{h.classList.toggle("sched-on",on);\n'
            '    bs.forEach(b=>b.setAttribute("aria-pressed",(b.dataset.view==="sched")===on));\n'
            '    const main=document.getElementById("content");\n'
            '    scrollTo(0,0);if(main)main.scrollTop=0;\n'
            '    const info=document.querySelector(".poster .info");   // and the information, to its top\n'
            '    if(info){info.scrollTop=0;requestAnimationFrame(()=>{info.scrollTop=0;});}\n'
            '    if(window.__cues)window.__cues();};\n'
            '  const fit=()=>{const v=document.querySelector(".view"),tg=v&&v.querySelector(".core .tg");\n'
            '    if(!tg)return;const t=tg.getBoundingClientRect(),c=tg.clientLeft;\n'
            '    tg.querySelectorAll(".tg-o").forEach((o,i)=>{const r=o.getBoundingClientRect();\n'
            '      v.style.setProperty("--l"+(i+1),(r.left-t.left-c)+"px");\n'
            '      v.style.setProperty("--w"+(i+1),r.width+"px");});};\n'
            # The halves are measured again whenever the pill itself changes size --
            # a window resize, a page zoom, the font landing -- not only on the
            # `resize` event, which a zoomed page can fire before it has laid out.
            '  fit();addEventListener("resize",fit);addEventListener("load",fit);\n'
            '  if(window.visualViewport)visualViewport.addEventListener("resize",fit);\n'
            '  if(window.ResizeObserver){const t=document.querySelector(".view .core .tg");\n'
            '    if(t)new ResizeObserver(fit).observe(t);}\n'
            '  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(fit);\n'
            '  bs.forEach(b=>b.addEventListener("click",()=>{\n'
            '    const on=b.dataset.view==="sched";\n'
            '    if(on!==h.classList.contains("sched-on"))show(on);}));\n'
            '  show(location.hash==="#schedule");\n'
            '})();</script>')


SCHED_CSS = '''
  /* The calendar view, in the spine's place. Switched on
     by html.sched-on; the spine, its numbers, its grid and its hint go. */
  .sched{display:none;width:100%;
    --sched-line:#f3eca0}   /* pale yellow on the green; the other palettes keep their own grid */
  html[data-theme] .sched{--sched-line:var(--grid-line)}
  html[data-theme=paper] .sched{--sched-line:#9d9d99}   /* grey on the paper, as in the book */
  html[data-theme=dark] .sched{--sched-line:var(--a-ink)}   /* the page's own ink, light on the dark */
  html.sched-on .sched{display:block;animation:sched-in .3s ease}
  @keyframes sched-in{from{opacity:0}to{opacity:1}}
  /* Beside the spine it is wider than the spine's own column, by what the two
     side columns leave -- never closer to them than 40px, and never past
     640px, where the cards' type would be larger than the poster's. */
  @media not all and (max-width:__NARROW__px){
    /* Wide enough for the room the side columns leave (never nearer than 40px,
       never past 640px) -- or, when the screen is tall enough that the rows
       would stop short of its foot, as wide as makes them reach it: the rows
       are 3:2 cards in two columns, so the grid is rows * width / 3 tall.
       That wider size may come within 16px of the columns, and no further. */
    .sched{--room:calc(100vw - var(--tools,0px) - 2 * (var(--col) + var(--pad)));
      --fill:min(calc(3 * (100svh - 8vh - 14px - 28px - 28px) / var(--rows)), calc(var(--room) - 32px), 900px);
      --sw:max(100%, min(calc(var(--room) - 80px), 640px), var(--fill));
      width:var(--sw);margin-left:calc((100% - var(--sw)) / 2);margin-top:14px}
  }
  /* the ground's grid stays under the calendar */
  html.sched-on .sched{position:relative;z-index:1}
  html.sched-on .stage>.spine,html.sched-on .t-lecno{display:none !important}
  /* The switch, fixed top centre of the page's own column (the tools panel,
     when up, takes its width off the right). It is set as a chip is -- the
     same size, line and padding round the capitals, drawn inside the type's
     layers so the line glows with the words -- as an outlined pill of two
     halves, the chosen one ringed again. The buttons are only hit areas. */
  .view{--vfs:__VIEWFS__;position:fixed;z-index:3;top:var(--pad);
    left:calc((100vw - var(--tools,0px)) / 2);transform:translateX(-50%);width:max-content}
  .view .t{--fs:var(--vfs)}
  .tg{display:inline-flex;white-space:nowrap;
    border:1px solid currentColor;border-radius:999px;position:relative}
  /* the ring sits on the outer line: a negative margin takes it over it, and
     it is its own element so that it can slide from one half to the other */
  .tg-ring{position:absolute;top:-1px;bottom:-1px;left:var(--l1,-1px);width:var(--w1,50%);
    border:1px solid currentColor;border-radius:999px;background:currentColor;
    transition:left .3s cubic-bezier(.3,0,.2,1),width .3s cubic-bezier(.3,0,.2,1)}
  html.sched-on .tg-ring{left:var(--l2,50%);width:var(--w2,50%)}
  .tg-o{position:relative;z-index:1;display:block;text-align:center;margin:-1px;
    padding:.3em .6em .16em;border:1px solid transparent;border-radius:999px;
    transition:color .3s ease}
  /* the chosen half is filled with the ink and its word goes to the glow's
     yellow -- on the two crisp layers; the others keep the halo's own colours */
  html:not(.sched-on) .view :is(.ink,.core) .tg-o:first-child,
  html.sched-on .view :is(.ink,.core) .tg-o:nth-child(2){color:var(--glow)}
  @supports (text-box:trim-both cap alphabetic){
    .tg-o{text-box:trim-both cap alphabetic;padding:.38em .6em}
  }
  .view .t{pointer-events:none}
  .view-b{position:absolute;z-index:2;top:0;bottom:0;margin:0;padding:0;border:0;
    background:none;cursor:pointer;border-radius:999px;opacity:0}
  .view-l{left:0;width:var(--w1,50%)}.view-r{right:0;width:var(--w2,50%)}
  .view-b:focus-visible{opacity:1;outline:2px solid var(--a-ink);outline-offset:2px}
  .sched-head,.sched-grid{display:grid;grid-template-columns:1fr 1fr}
  .sched-head{margin-bottom:4px;justify-items:center}
  .sched-grid{border-top:1px solid var(--sched-line);border-left:1px solid var(--sched-line)}
  .sd.e{aspect-ratio:3/.6}
  .sd{position:relative;display:block;min-width:0;aspect-ratio:3/2;
    border-right:1px solid var(--sched-line);border-bottom:1px solid var(--sched-line)}
  .sc{margin:0;padding:0;border-top:0;border-left:0;font:inherit;text-align:left;cursor:pointer;
    overflow:hidden;container-type:inline-size;background:#33362f;
    -webkit-appearance:none;appearance:none}
  /* the cover is shown as it was made: any darkening or tint is in the file */
  .sc-img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
  /* chosen, or reached by keyboard: the grid's own line colour, drawn as the
     poster's type is -- a crisp line, and a glow that falls inward from it,
     tight and then wide */
  .sc{outline:none}
  .sc.active::after,.sc:focus-visible::after{content:"";position:absolute;inset:0;
    border:1px solid var(--sched-line);pointer-events:none;
    box-shadow:inset 0 0 6px 1px var(--sched-line),inset 0 0 22px 4px var(--sched-line)}
  /* the words on a card are plain white, no effect, so they stay sharp over
     a photograph. SAT / SUN above are the poster's type. */
  .sc{color:#fff}
  .sc>span{position:absolute;font-weight:400;letter-spacing:.004em;text-wrap:balance}
  .sc-d{left:3cqw;top:2cqw;font-size:6.9cqw;line-height:1;letter-spacing:-.02em}
  /* the speaker is as large as the title and breaks narrow, as sched_who sets it */
  .sc-w{right:3cqw;top:2.2cqw;width:max-content;white-space:nowrap;text-align:right;font-size:6.6cqw;line-height:1.02}
  .sc-w small{display:block;font-size:.76em;line-height:1.04;white-space:normal;width:max-content;max-width:48cqw;margin-left:auto}
  .sc-t{left:3cqw;max-width:86%;bottom:3cqw;font-size:6.9cqw;line-height:1}
  @media (max-width:__NARROW__px){
    /* the whole width */
    html.sched-on .stage{width:calc(100vw - 2 * var(--pad))}
    /* under the logo and the links, which the spine's own empty top clears */
    .sched{margin-top:48px}
  }'''


def tools_panel():
    """A side panel for placing and sizing the roles. It appears on ?tools only —
    the poster itself should not ship a dev panel. It edits the same three tables
    the build reads, and prints ROLES back as Python to paste into this file."""
    data = json.dumps(dict(roles=ROLES, text=TEXT, sets=COLOUR_SETS,
                           base=BASE, baseSize=BASE_SIZE, walkStop=WALK_STOP, track=TRACK, lead=LEAD,
                           sizes=TEXT_SIZES, markStep=MARK_STEP, markType=MARK_TYPE,
                           baseBack=BASE_BACK, markBack=MARK_BACK, blc=BACKLIGHT_COLOUR,
                           corners=list(CORNERS), copy=COPY, tag=ROLE_TAG, links=LINKS),
                      ensure_ascii=False)
    return ('<aside class="tools" id="tools"></aside>\n<script>'
            + PANEL_JS.replace('__DATA__', data) + '</script>')


def page(inline, spine=None, cols=None, rows=None, tools=False):
    spine = SPINE if spine is None else spine
    cols = SPINE_COLS if cols is None else cols
    rows = SPINE_ROWS if rows is None else rows
    grain = grain_url()
    return (HEAD.replace('__FONTS__', font_faces(inline))
                .replace('__TYPEBASE__', TYPE_CSS)
                .replace('__TOOLSCSS__', TOOLS_CSS if tools else '').replace('__TYPECSS__', type_css()).replace('__THEMECSS__', theme_css())
                .replace('__TYPECSS_SMALL__', type_css_small())
                .replace('__LECCSS__', ROOM_CSS.replace('__RPD__', ramp(STEPS['t14']['size'][1], STEPS['t14']['size'][0])).replace('__RPW__', ramp(STEPS['t16']['size'][1], STEPS['t16']['size'][0])).replace('__RPT__', ramp(STEPS['t20']['size'][1], STEPS['t20']['size'][0])) + LEC_CSS.replace('__WHOGAP__', str(TEXT['lecw'].get('gap', 0))) + SCHED_CSS.replace('__NARROW__', str(NARROW)).replace('__VIEWFS__', ramp(STEPS['t14']['size'][1] * .78, STEPS['t14']['size'][0] * .78)))
                .replace('__CLOSEFS__', ramp(28, 36))
                .replace('__GRAINURL__', grain).replace('__GRAINA__', str(GRAIN['opacity']))
                .replace('__GRAINSIZE__', f"{GRAIN['tile']}px")
                .replace('__GRAIN2__', f"{GRAIN['tile'] / 2:g}px")
                .replace('__GRAIN3__', f"{GRAIN['tile'] / 3:g}px")
                .replace('__CELL__', ramp(CELL * SPINE_SMALL, CELL))
                .replace('__LENS__', ramp(LENS * SPINE_SMALL, LENS))
                .replace('__FEATHER__', ramp(FEATHER * SPINE_SMALL, FEATHER))
                .replace('__MARKFS__', ramp(MARK_STEP['size'][1], MARK_STEP['size'][0]))
                .replace('__NARROW__', str(NARROW)).replace('__MID__', str((NARROW + WIDE) // 2))
                .replace('__COLS__', f'{cols:g}').replace('__ROWS__', str(rows))
            + BODY.replace('__NARROW__', str(NARROW)).replace('__SPINE__', spine).replace('__SCHED__', schedule_html()).replace('__VIEW__', view_html()).replace('__LECS__', lectures_html()).replace('__CUES__', cues() + swatches(cls='themes themes-m')).replace('__CORNERS__', corners()).replace('__BACKLIGHT__', backlight_defs()).replace('__THEMEPICK__', THEME_PICK).replace('__SPINETONES__', json.dumps({c.upper(): f'--sp-{k}' for k, c in THEMES[THEME_DEFAULT]['spine'].items()}))
            + room_pages()
            + (tools_panel() if tools else ''))


repo_doc = ('<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            + page(False, tools=True).replace('</style>', '</style>\n</head>\n<body>', 1) + '</body>\n</html>\n')
open(os.path.join(REPO, 'index.html'), 'w').write(repo_doc)
# the artifact is the poster itself, fonts inlined
art = page(True)
open(os.path.join(REPO, 'artifact.html'), 'w').write(art)
print(f'index.html {len(repo_doc)//1024} KB ({SPINE_COLS:g}x{SPINE_ROWS}) · '
      f'artifact.html {len(art)//1024} KB')


# ---------------------------------------------------------------------------
# The social cut: the phone poster in a 1080x1350 frame, for screen recordings
# posted as 4:5. The frame is an iframe, so the poster's own viewport IS the
# 4:5 box and every vw, svh and breakpoint in it answers to that and not to
# the phone round it -- the layout is the phone's, only shorter. social.html is
# the frame, social-poster.html what it holds. Both are published under
# social-media-poster/, as index.html and poster.html; the poster's fonts and
# images are the site's, one level up, which its <base> points at.
#
# Against the site: no type of its own. The words are two pieces of lettering
# drawn in Figma on the 1080x1350 frame, glow and all, and exported as SVGs
# the size of their own corner of it: each is pinned to that corner of the
# canvas at canvas-width / 1080, which is where they sat in the drawing.
# Everything the site sets in type is left out.
ROLES.clear()
# LETTERING_SCALE sets them smaller than drawn, and they shrink toward their
# own words, not their corner: the margins between the ink and the frame's
# edges (in 1080 units, measured off the drawings) stay as drawn.
LETTERING_SCALE = .8
LETTERING = dict(
    tr=('top-right.svg', 793, dict(top=48, right=60)),
    bl=('bottom-left.svg', 643, dict(bottom=28, left=47.5)),
)
LETTERING_HTML = ''.join(
    f'<img class="lettering {k}" src="social-media-poster/{f}" alt="" style="'
    f'width:calc({w * LETTERING_SCALE:g} / 1080 * 100vw);'
    + ''.join(f'{side}:calc({m * (1 - LETTERING_SCALE):g} / 1080 * 100vw);'
              for side, m in margins.items())
    + '">' for k, (f, w, margins) in LETTERING.items())
GRAIN_PX = 50   # the tile, in screen px; the site draws its own at 76
SOCIAL_CSS = '''
  @media (max-width:__NARROW__px){
    :root{--pad:24px}
    /* the xray: the lens, large and still, in the middle of the frame */
    .lens{display:block !important;--lens:25vw !important;--feather:2vw !important;
      transform:translate(50vw,50svh) translate(-50%,-50%) !important}
    /* nothing at the foot; the spine narrower than the site's */
    :root{--info-panel:0px;
      --cell:calc((100vw - 2 * var(--pad)) * .5 / __COLS__)}
    /* no ground laid over the spine at the top or the foot: it runs clean
       off both edges of the frame */
    main::before,main::after{display:none}
    /* the site's hints and its Sign up are for a visit, not a recording */
    .cue,.poster>.head-r{display:none !important}
  }
  /* over the grain: the drawings carry their own */
  .lettering{position:fixed;z-index:5;display:block;height:auto;pointer-events:none}
  .lettering.tr{top:0;right:0}
  .lettering.bl{bottom:0;left:0}
  .loop-copy{position:relative;pointer-events:none;flex-shrink:0}
  .loop-copy .spine.anim,.loop-copy .spine.pics{position:absolute;left:0;top:0}
  /* The grain is drawn in screen pixels, not the poster's: the frame hands
     down how far it scales the poster (--k) and the tile is sized against it,
     so the grain is as fine on a phone as on a monitor -- and finer than the
     site's: a tile of GRAIN_PX on screen. */
  .grain{background-size:calc(__GRAIN_PX__px / var(--k,1)) calc(__GRAIN_PX__px / var(--k,1))}
'''.replace('__NARROW__', str(NARROW)).replace('__COLS__', f'{SPINE_COLS:g}')\
   .replace('__GRAIN_PX__', str(GRAIN_PX))
social = page(False).replace('<style>', '<script>window.__social=1</script>\n<style>', 1)
# its own sheet, after the phone rules it overrides: the main one ends inside
# an unclosed block, which would swallow anything appended to it
social = social.replace('</style>', '</style>\n<style>' + SOCIAL_CSS + '</style>', 1)
# The spine climbs on its own, round and round. A copy of the drawing hangs
# under the real one, one PERIOD down; the scroll runs up the page and, once it
# has come a whole period, steps back by exactly that -- the frame after the
# step is the frame before it, so the loop has no seam. The animals are copied
# across as they change, or the step would swap one set for another. A touch,
# a wheel or an open lecture stops it; it picks up again SOCIAL_IDLE ms after.
# One round takes 12s, and it runs one round and stops where it started;
# ?rounds= runs that many (0 for ever), ?loop= sets the seconds, ?speed= px a
# second instead, and ?speed=0 leaves it still.
SOCIAL_JS = """<script>(function(){
  const main=document.getElementById('content'),stage=main&&main.querySelector('.stage');
  if(!stage)return;
  // one round of the spine in LOOP seconds, whatever size it is drawn at
  const q=/[?&]speed=([\\d.]+)/.exec(location.search), l=/[?&]loop=([\\d.]+)/.exec(location.search),
        LOOP=l?+l[1]:12, IDLE=2500, GAP=4,
        n=/[?&]rounds=(\\d+)/.exec(location.search), ROUNDS=n?+n[1]:1;
  // what is left to run: set by start(), and 0 until then, so nothing moves
  // before the first frame is placed
  let left=0;
  const copy=document.createElement('div');
  copy.className='loop-copy';copy.setAttribute('aria-hidden','true');
  const c=stage.cloneNode(true);
  c.querySelectorAll('.lec').forEach(e=>e.remove());
  c.querySelectorAll('[id]').forEach(e=>e.removeAttribute('id'));
  c.querySelectorAll('[aria-label]').forEach(e=>e.removeAttribute('aria-label'));
  c.classList.remove('stage');copy.appendChild(c);
  stage.after(copy);
  const src=stage.querySelector('.spine.anim .glyphs'),dst=copy.querySelector('.spine.anim .glyphs');
  if(src&&dst)new MutationObserver(()=>{dst.innerHTML=src.innerHTML;})
    .observe(src,{subtree:true,childList:true,attributes:true,characterData:true});
  const cell=()=>stage.offsetWidth/"""+f"{SPINE_COLS:g}"+""";
  const place=()=>{copy.style.marginTop=(GAP*cell()-(stage.offsetHeight-stage.querySelector('svg').getBoundingClientRect().height))+'px';
    c.style.cssText='position:relative;width:'+stage.offsetWidth+'px';};
  place();addEventListener('resize',place);
  const period=()=>copy.getBoundingClientRect().top-stage.getBoundingClientRect().top;
  let y=main.scrollTop,last=performance.now(),held=0,down=false;
  const hold=()=>{held=performance.now();y=main.scrollTop;};
  ['pointerdown','touchstart','wheel'].forEach(e=>main.addEventListener(e,()=>{down=e!=='wheel';hold();},{passive:true}));
  ['pointerup','pointercancel','touchend'].forEach(e=>addEventListener(e,()=>{down=false;hold();},{passive:true}));
  main.addEventListener('scroll',()=>{const P=period();
    if(P>0&&main.scrollTop>=P){main.scrollTop-=P;y-=P;}},{passive:true});
  // The lens lights whichever number is at its middle -- and lights it in the
  // drawing and its copy both, so the step back at the end of a round, which
  // swaps one for the other under the lens, changes nothing on screen.
  const sets=[stage,c].map(root=>{
    const pics=[...root.querySelectorAll('.pic')];
    return [...root.querySelectorAll('.t-lecno')].map(n=>
      ({n,p:pics.find(g=>g.dataset.seg===n.dataset.lec)}));});
  const all=sets.flat();let lit;
  function light(){
    if(document.querySelector('.lec.open'))return;
    const cy=innerHeight/2,R=innerWidth*.25/2*.8;let best=null,bd=R;
    all.forEach(o=>{const r=o.n.getBoundingClientRect(),d=Math.abs(r.top+r.height/2-cy);
      if(d<bd){bd=d;best=o;}});
    const i=best?best.n.dataset.lec:null;if(i===lit)return;lit=i;
    all.forEach(o=>{const on=o.n.dataset.lec===i;o.n.classList.toggle('on',on);
      if(o.p)o.p.classList.toggle('on',on);});}
  // It starts with the whole of 01 just under the lens, on its way up into
  // it. The copy's 01 is the one used: the real one is already in the lens
  // at the top of the page, and a scroll cannot go further up than that.
  function start(){
    const g=c.querySelector('.seg');if(!g)return;
    const want=innerHeight/2+innerWidth*.25/2+8;
    main.scrollTop+=g.getBoundingClientRect().top-want;y=main.scrollTop;
    left=ROUNDS>0?ROUNDS*period():Infinity;}
  if(document.readyState==='complete')setTimeout(start,0);
  else addEventListener('load',()=>setTimeout(start,0));
  (function tick(now){light();
    const dt=Math.min(now-last,100);last=now;
    const busy=down||document.querySelector('.lec.open')||now-held<IDLE;
    const P=period(),SPEED=q?+q[1]:P/LOOP;
    if(!busy&&SPEED>0&&left>0){
      // the last step lands exactly a whole number of rounds on: the frame
      // it stops on is the frame it started on
      const d=Math.min(SPEED*dt/1000,left);left-=d;
      y+=d;if(P>0&&y>=P)y-=P;main.scrollTop=y;}
    else y=main.scrollTop;
    requestAnimationFrame(tick);})(last);
})();</script>
"""
SOCIAL_DIR = os.path.join(REPO, 'social-media-poster')
os.makedirs(SOCIAL_DIR, exist_ok=True)
open(os.path.join(SOCIAL_DIR, 'poster.html'), 'w').write(
    '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<base href="../">\n'
    '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
    + social.replace('</style>', '</style>\n</head>\n<body>', 1) + LETTERING_HTML + SOCIAL_JS + '</body>\n</html>\n')
open(os.path.join(SOCIAL_DIR, 'index.html'), 'w').write('''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>te online lecture · 4:5</title>
<style>
  html,body{margin:0;height:100%;background:#000;overflow:hidden;overscroll-behavior:none}
  body{display:grid;place-items:center}
  /* The poster is laid out at one size, 1080 x 1350 at .6, and scaled to
     the screen: as wide as it, or as tall, whichever runs out first. Every
     phone then records the same composition, to the pixel. */
  .fit{width:calc(648px * var(--k,1));height:calc(810px * var(--k,1));overflow:hidden}
  iframe{display:block;border:0;width:648px;height:810px;
    transform:scale(var(--k,1));transform-origin:0 0}
</style>
</head>
<body><div class="fit"><iframe src="poster.html" title="te online lecture"></iframe></div>
<script>
  const f=document.querySelector('iframe');
  const fit=()=>{const k=Math.min(innerWidth/648, innerHeight/810);
    document.documentElement.style.setProperty('--k',k);
    try{f.contentDocument.documentElement.style.setProperty('--k',k);}catch(e){}};
  fit();addEventListener('resize',fit);f.addEventListener('load',fit);
</script>
</body>
</html>
''')
print('social-media-poster/index.html + poster.html')
