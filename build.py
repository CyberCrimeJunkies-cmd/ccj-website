#!/usr/bin/env python3
"""
Cyber Crime Junkies static site generator.
Runs at Netlify build time (Netlify's servers have network access).
Fetches the Buzzsprout RSS feed fresh on every build and generates:
  - homepage (single clean <title>, canonical, schema)
  - one page per episode (transcript, FAQ block, schema, canonical)
  - about / book-series / resources pages
  - sitemap.xml, robots.txt

No external pip packages required — stdlib only, so it runs on Netlify's
default Python image with zero install step.
"""

import os
import re
import html
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

RSS_URL = "https://feeds.buzzsprout.com/2014652.rss"
SITE_URL = "https://cybercrimejunkies.com"
SITE_NAME = "Cyber Crime Junkies"
OUT_DIR = "dist"
DEFAULT_OG_IMAGE = f"{SITE_URL}/images/dm-hero-office.jpg"
SHOW_DESCRIPTION = ("Cyber Crime Junkies is a true crime podcast and YouTube show about cybercrime and AI security, "
                    "hosted by David Dean Mauro. Real stories, live training for leaders, and the Moving Target thriller trilogy.")
SAME_AS = [
    "https://www.youtube.com/@cybercrimejunkies",
    "https://www.buzzsprout.com/2014652",
    "https://podcasts.apple.com/us/podcast/cyber-crime-junkies/id1633932941",
    "https://open.spotify.com/show/5y4U2v51gztlenr8TJ2LJs",
    "https://chaosbrief.substack.com/",
    "https://www.linkedin.com/newsletters/the-chaos-brief-6941459114879311872/",
]

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "podcast": "https://podcastindex.org/namespace/1.0",
    "content": "http://purl.org/rss/1.0/modules/content/",
}


TOPIC_HUBS = [
    {
        "slug": "ransomware",
        "label": "Ransomware Players and Stories",
        "description": "Real ransomware attacks, what recovery actually looks like, and how to reduce your risk before it happens to you.",
        "keywords": ["ransomware", "revil", "kaseya", "extortion", "lockbit"],
    },
    {
        "slug": "social-engineering",
        "label": "Social Engineering",
        "description": "Phishing, pretexting, voice cloning, and the human manipulation tactics behind most breaches.",
        "keywords": ["social engineering", "phishing", "swatting", "osint", "deepfake", "voice cloning", "manipulat"],
    },
    {
        "slug": "ai-security",
        "label": "AI Trends and Stories",
        "description": "What AI actually changes about cyber risk — for attackers, defenders, and everyday business decisions.",
        "keywords": ["ai ", " ai", "artificial intelligence", "agentic", "chatgpt", "claude", "truth machine", "creativity"],
    },
    {
        "slug": "cmmc-compliance",
        "label": "Compliance News, HIPAA and CMMC",
        "description": "CMMC, HIPAA, NIST, and the compliance requirements reshaping small business contracts and healthcare data rules.",
        "keywords": ["cmmc", "compliance", "nist", "audit", "regulation", "attestation", "hipaa"],
    },
    {
        "slug": "smb-defense",
        "label": "How To Stay Safe Online",
        "description": "Practical cybersecurity guidance built for small and mid-sized businesses without a dedicated security team.",
        "keywords": ["small business", "smb", "msp", "managed service", "small organizations"],
    },
]


def classify_episode(ep):
    haystack = (ep["title"] + " " + ep["summary_plain"]).lower()
    matched = []
    for hub in TOPIC_HUBS:
        if any(kw in haystack for kw in hub["keywords"]):
            matched.append(hub["slug"])
    return matched


def slugify(text):
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")[:80]


def strip_html(raw):
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def truncate(text, length):
    if len(text) <= length:
        return text
    cut = text[:length].rsplit(" ", 1)[0]
    return cut.rstrip(",.;: ") + "..."


def fetch_feed():
    req = urllib.request.Request(RSS_URL, headers={"User-Agent": "Mozilla/5.0 (Netlify build)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def parse_episodes(xml_bytes):
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    episodes = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        guid = (item.findtext("guid") or "").strip()
        pub_date_raw = (item.findtext("pubDate") or "").strip()
        summary = item.findtext("itunes:summary", default="", namespaces=NS)
        description = item.findtext("description", default="", namespaces=NS)
        content_encoded = item.findtext("content:encoded", default="", namespaces=NS)
        duration = item.findtext("itunes:duration", default="", namespaces=NS)
        season = item.findtext("itunes:season", default="", namespaces=NS)
        episode_num = item.findtext("itunes:episode", default="", namespaces=NS)
        image_el = item.find("itunes:image", NS)
        image = image_el.get("href") if image_el is not None else ""
        enclosure_el = item.find("enclosure")
        audio_url = enclosure_el.get("url") if enclosure_el is not None else ""
        transcript_el = item.find("podcast:transcript", NS)
        transcript_url = transcript_el.get("url") if transcript_el is not None else ""
        chapters = []
        for ch in item.findall(".//{http://podlove.org/simple-chapters}chapter"):
            chapters.append({"start": ch.get("start"), "title": ch.get("title")})

        try:
            pub_date = datetime.strptime(pub_date_raw[:25].strip(), "%a, %d %b %Y %H:%M:%S")
        except ValueError:
            pub_date = None

        slug = slugify(title) or slugify(guid)

        episodes.append({
            "title": title.strip(),
            "slug": slug,
            "guid": guid,
            "pub_date": pub_date,
            "pub_date_display": pub_date.strftime("%B %d, %Y") if pub_date else "",
            "pub_date_iso": pub_date.isoformat() if pub_date else "",
            "summary_plain": strip_html(summary),
            "description_html": content_encoded or description,
            "duration": duration,
            "season": season,
            "episode_num": episode_num,
            "image": image,
            "audio_url": audio_url,
            "transcript_url": transcript_url,
            "chapters": chapters,
        })
    episodes.sort(key=lambda e: e["pub_date"] or datetime.min, reverse=True)
    return episodes


def base_head(title, description, canonical_path, extra_schema="", og_image="", noindex=False):
    canonical = f"{SITE_URL}{canonical_path}"
    og_image = og_image or DEFAULT_OG_IMAGE
    robots = '<meta name="robots" content="noindex, follow">\n' if noindex else ""
    return f"""<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<link rel="canonical" href="{canonical}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE_NAME}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@cybercrimejunky">
<meta property="og:image" content="{html.escape(og_image)}">
<meta name="twitter:image" content="{html.escape(og_image)}">
{robots}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Anton&family=Montserrat:wght@800&family=Permanent+Marker&display=swap">
<link rel="stylesheet" href="{STYLE_HREF}">
{extra_schema}"""


def nav():
    return """<header class="site-header">
  <div class="banner"><a href="/contact">Complimentary Cyber Awareness &amp; AI Workshops Now Available &mdash; Reach Out Today</a></div>
  <nav class="nav">
    <a class="brand" href="/"><img src="/images/logo.png" alt="Cyber Crime Junkies logo" class="logo-img"> Cyber Crime Junkies</a>
    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="nav-links" aria-label="Open menu"><span></span><span></span><span></span></button>
    <div class="nav-links" id="nav-links">
    <a href="/speaking">Organizations</a>
    <a href="/episodes">Listen</a>
    <a href="/book-series">Read</a>
    <a href="/resources">Resources</a>
    <a href="/chaos-brief-newsletter">Chaos Brief</a>
    <a href="/about">About</a>
    <a class="nav-cta" href="/contact">Contact</a>
    </div>
  </nav>
  <script>
  (function () {
    var p = location.pathname;
    if (p.length > 1 && p.slice(-1) === "/") { p = p.slice(0, -1); }
    if (p.indexOf("/episode/") === 0) { p = "/episodes"; }
    document.querySelectorAll(".nav a:not(.brand)").forEach(function (a) {
      var h = a.getAttribute("href");
      if (h !== "/" && (p === h || p.indexOf(h + "/") === 0)) { a.classList.add("active"); }
    });
    var nav = document.querySelector(".nav"), btn = document.querySelector(".nav-toggle");
    if (nav && btn) {
      btn.addEventListener("click", function () {
        var open = nav.classList.toggle("open");
        btn.setAttribute("aria-expanded", open ? "true" : "false");
        btn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      });
    }
  })();
  </script>
</header>"""


def footer():
    return f"""<footer class="site-footer">
    <div class="footer-columns">
      <div class="footer-col">
        <h4>Pages</h4>
        <a href="/">Home</a>
        <a href="/book-series">Book Series</a>
        <a href="/chaos-brief-newsletter">Chaos Brief Newsletter</a>
        <a href="/resources">Resources</a>
        <a href="/episodes">Episodes</a>
        <a href="/about">About</a>
        <a href="/speaking">Speaking</a>
        <a href="/contact">Contact Us</a>
      </div>
      <div class="footer-col">
        <h4>Resources</h4>
        <a href="/privacy-policy">Privacy Policy</a>
        <a href="/guest-policy">Podcast Guest Policy</a>
        <a href="/files/david-dean-mauro-media-kit.pdf" download>Media Kit (PDF)</a>
        <a href="/resources">Resources (Download Guides)</a>
      </div>
      <div class="footer-col">
        <h4>Follow Our Podcast</h4>
        <a href="https://www.youtube.com/@cybercrimejunkies">YouTube</a>
        <a href="https://www.buzzsprout.com/2014652">Listen Everywhere</a>
      </div>
    </div>
    <p>&copy; 2026 David Dean Mauro &mdash; Cyber Crime Junkies Media</p>
    </footer>"""


def iso_duration(raw):
    raw = (raw or "").strip()
    if not raw:
        return ""
    try:
        parts = [int(p) for p in raw.split(":")]
    except ValueError:
        return ""
    secs = 0
    for p in parts:
        secs = secs * 60 + p
    h, rem = divmod(secs, 3600)
    m, sec = divmod(rem, 60)
    return f"PT{h}H{m}M{sec}S" if h else f"PT{m}M{sec}S"


def ld_script(data):
    return '<script type="application/ld+json">\n' + json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/") + "\n</script>"


def episode_schema(ep):
    data = {
        "@context": "https://schema.org",
        "@type": "PodcastEpisode",
        "name": ep["title"],
        "url": f"{SITE_URL}/episode/{ep['slug']}",
        "description": ep["summary_plain"][:300],
        "partOfSeries": {"@type": "PodcastSeries", "name": SITE_NAME, "url": SITE_URL, "webFeed": RSS_URL},
        "author": {"@type": "Person", "name": "David Dean Mauro"},
    }
    if ep["pub_date_iso"]:
        data["datePublished"] = ep["pub_date_iso"]
    dur = iso_duration(ep["duration"])
    if dur:
        data["timeRequired"] = dur
    if ep["image"]:
        data["image"] = ep["image"]
    if ep["audio_url"]:
        data["associatedMedia"] = {"@type": "MediaObject", "contentUrl": ep["audio_url"]}
        if dur:
            data["associatedMedia"]["duration"] = dur
    if ep["season"]:
        data["partOfSeason"] = {"@type": "PodcastSeason", "seasonNumber": ep["season"]}
    if ep["episode_num"]:
        data["episodeNumber"] = ep["episode_num"]
    return ld_script(data)


def site_schema():
    person = {
        "@type": "Person",
        "@id": f"{SITE_URL}/#host",
        "name": "David Dean Mauro",
        "alternateName": "Dean Mauro",
        "jobTitle": "Host, Cyber Crime Junkies",
        "description": "Host of Cyber Crime Junkies, author of the Moving Target Trilogy, former trial lawyer, FBI InfraGard member, and VP of Strategic Growth at NetGain Technologies.",
        "url": f"{SITE_URL}/about",
        "image": f"{SITE_URL}/images/dm-hero-office.jpg",
    }
    org = {
        "@type": "Organization",
        "@id": f"{SITE_URL}/#org",
        "name": SITE_NAME,
        "url": SITE_URL,
        "logo": f"{SITE_URL}/images/logo.png",
        "email": "cybercrimejunkies@gmail.com",
        "founder": {"@id": f"{SITE_URL}/#host"},
        "sameAs": SAME_AS,
    }
    series = {
        "@type": "PodcastSeries",
        "@id": f"{SITE_URL}/#podcast",
        "name": SITE_NAME,
        "url": SITE_URL,
        "description": SHOW_DESCRIPTION,
        "webFeed": RSS_URL,
        "author": {"@id": f"{SITE_URL}/#host"},
        "publisher": {"@id": f"{SITE_URL}/#org"},
        "sameAs": SAME_AS,
    }
    website = {
        "@type": "WebSite",
        "@id": f"{SITE_URL}/#website",
        "name": SITE_NAME,
        "url": SITE_URL,
        "description": SHOW_DESCRIPTION,
        "publisher": {"@id": f"{SITE_URL}/#org"},
    }
    return ld_script({"@context": "https://schema.org", "@graph": [website, org, person, series]})


def books_schema():
    books = [
        ("Moving Target: The Art of Online Camouflage", 1),
        ("Moving Target: The Obedient Machine", 2),
        ("Moving Target: The Ghost and the Machine", 3),
    ]
    series = {
        "@context": "https://schema.org",
        "@type": "BookSeries",
        "name": "Moving Target Trilogy",
        "url": f"{SITE_URL}/book-series",
        "author": {"@type": "Person", "name": "David Dean Mauro", "alternateName": "Dean Mauro"},
        "hasPart": [{"@type": "Book", "name": n, "position": p, "author": {"@type": "Person", "name": "Dean Mauro"}} for n, p in books],
    }
    return ld_script(series)


def about_schema():
    return ld_script({
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "url": f"{SITE_URL}/about",
        "name": "About Cyber Crime Junkies",
        "description": SHOW_DESCRIPTION,
        "mainEntity": {"@type": "Person", "name": "David Dean Mauro", "alternateName": "Dean Mauro", "url": f"{SITE_URL}/about"},
    })


PAGE_SCHEMA = {}


def json_str(s):
    return html.unescape(s).replace('"', '\\"').replace("\n", " ")


def json_str(s):  # noqa: F811 - simple escaper, redefined intentionally
    s = (s or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", "")
    return f'"{s}"'


def render_episode_page(ep):
    title = f"{ep['title']} | Cyber Crime Junkies"
    desc = truncate(ep["summary_plain"], 155) if ep["summary_plain"] else f"{ep['title']} on Cyber Crime Junkies."
    answer_block = truncate(ep["summary_plain"], 300) if ep["summary_plain"] else ""

    chapters_html = ""
    if ep["chapters"]:
        rows = "\n".join(f"<li><span class='ts'>{html.escape(c['start'] or '')}</span> {html.escape(c['title'] or '')}</li>" for c in ep["chapters"])
        chapters_html = f"<section class='chapters'><h2>Chapters</h2><ul>{rows}</ul></section>"

    transcript_html = ""
    if ep["transcript_url"]:
        transcript_html = f"<p class='transcript-link'><a href='{ep['transcript_url']}'>Read the full transcript</a></p>"

    meta = " &middot; ".join(filter(None, [
        f"Season {ep['season']}" if ep["season"] else "",
        f"Episode {ep['episode_num']}" if ep["episode_num"] else "",
        ep["pub_date_display"],
    ]))

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
{base_head(title, desc, f"/episode/{ep['slug']}", episode_schema(ep), og_image=ep["image"])}
</head>
<body>
{nav()}
<main class="episode-page">
  <article>
    <h1>{html.escape(ep['title'])}</h1>
    <p class="episode-meta">{meta}</p>
    {f'<p class="answer-block">{html.escape(answer_block)}</p>' if answer_block else ''}
    {f'<audio controls src="{ep["audio_url"]}"></audio>' if ep["audio_url"] else ''}
    <div class="episode-description">{ep['description_html']}</div>
    {chapters_html}
    {transcript_html}
  </article>
</main>
{footer()}
</body>
</html>"""
    return body


def render_homepage(episodes):
    title = "Cyber Crime Junkies | True Crime Stories & AI Security Podcast"
    desc = "Real cybercrime stories, live cyber and AI training for leaders, and the Moving Target thriller trilogy. Hosted by David Dean Mauro. New episodes every week."

    cards = ""
    for ep in episodes[:3]:
        cards += f"""<a class="episode-card" href="/episode/{ep['slug']}">
  <h3>{html.escape(ep['title'])}</h3>
  <p class="episode-meta">{ep['pub_date_display']}</p>
  <p>{html.escape(truncate(ep['summary_plain'], 140))}</p>
</a>"""

    schema = site_schema() + '\n<link rel="preload" as="image" href="/images/dm-hero-office.jpg">'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{base_head(title, desc, "/", schema)}
</head>
<body>
{nav()}
<main class="homepage">
  <section class="hero-full">
    <div class="hero-inner">
      <h1 class="hero-headline">Cyber Crime Is <br class="m-br"><span class="swap"><del>Computer</del><ins>Organized</ins></span> Crime.<br>Learn How To <span class="hero-red">Stop</span> It.</h1>
      <p class="hero-sub">Real cybercrime stories, live training for leaders, and the thriller trilogy built from 400+ interviews. Hosted by David Dean Mauro.</p>
    </div>
  </section>
<div class="proof-band">
    <div class="full"><span>Award-Winning Podcast</span><span class="dot">&middot;</span><span>9 Seasons</span><span class="dot">&middot;</span><span>400+ Interviews</span><span class="dot">&middot;</span><span>#1 Amazon New Release</span><span class="dot">&middot;</span><span>AI Governance</span><span class="dot">&middot;</span><span>Public Speaking</span><span class="dot">&middot;</span><span>Top 100 GoodPods</span></div>
    <div class="sm"><span>Award-Winning</span><span class="dot">&middot;</span><span>400+ Interviews</span><span class="dot">&middot;</span><span>#1 Amazon New Release</span><span class="dot">&middot;</span><span>Top 100 GoodPods</span></div>
  </div>
  <section class="trailer-section featured-video">
    <div class="video-embed">
      <iframe src="https://www.youtube.com/embed/sRQ9RHo9cyQ" title="Cyber Crime Junkies featured video" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe>
    </div>
    <a class="watch-youtube-link" href="https://youtu.be/sRQ9RHo9cyQ">Watch on YouTube</a>
  </section>
  <div class="lanes-banner">
    <h2 class="lanes-heading">Three Ways In. Pick Yours.</h2>
  </div>
  <section class="lanes">
    <div class="lane-card">
      <a class="lane-top-btn" href="/speaking">Organizations &amp; Leaders</a>
      <img loading="lazy" src="/images/speaking-bctc-1.jpg" alt="David Dean Mauro speaking on stage to a full room of business leaders" class="lane-img-stage">
      <div class="lane-body">
        <h2>Your Team Is the Target. Train Them First.</h2>
        <p>Live and virtual cyber and AI training built on real crimes. Your people act on it the same day.</p>
        <div class="lane-btns">
          <a class="buy-now-btn" href="/speaking">Find Out More</a>
          <a class="buy-now-btn lane-btn-alt" href="mailto:cybercrimejunkies@gmail.com">Contact David Dean Today</a>
        </div>
      </div>
    </div>
    <div class="lane-card">
      <a class="lane-top-btn" href="/episodes">Podcast Listeners &amp; Viewers</a>
      <img loading="lazy" src="/images/dean-closeup.jpg" alt="David Dean Mauro recording Cyber Crime Junkies at the studio microphone" class="lane-img-studio">
      <div class="lane-body">
        <h2>400+ Interviews. Zero Jargon.</h2>
        <p>Federal agents, ransomware negotiators, and the people who got hit, in plain language.</p>
        <div class="lane-btns">
          <a class="buy-now-btn" href="/episodes">Start Listening</a>
        </div>
      </div>
    </div>
    <div class="lane-card">
      <a class="lane-top-btn" href="/book-series">Newsletter &amp; Books</a>
      <img loading="lazy" src="/images/home-monitors.jpg" alt="Cyber Crime Junkies and all three Moving Target books on the studio monitor" class="lane-img-books">
      <div class="lane-body">
        <h2>Not Hacked. Selected.</h2>
        <p>The Chaos Brief newsletter, and the Moving Target Trilogy. Book 3, The Ghost and the Machine, out now.</p>
        <div class="lane-btns">
          <a class="buy-now-btn" href="/book-series">Start With Book 1</a>
          <a class="buy-now-btn lane-btn-alt" href="/chaos-brief-newsletter">Get the Chaos Brief</a>
        </div>
      </div>
    </div>
  </section>
  <section class="spotlight">
    <h2>Latest Episodes</h2>
    <div class="episode-grid">
      {cards}
    </div>
    <a class="see-all" href="/episodes">See more episodes</a>
  </section>
  <section class="buzzsprout-player">
    <div id="buzzsprout-large-player"></div>
    <script type="text/javascript" charset="utf-8" src="https://www.buzzsprout.com/2014652.js?container_id=buzzsprout-large-player&amp;player=large"></script>
  </section>


  <section class="home-studio-grid">
    <img loading="lazy" src="/images/home-hacking-hacker.jpg" alt="Cyber Crime Junkies studio shelf with Hacking the Hacker">
    <img loading="lazy" src="/images/home-monitors.jpg" alt="Cyber Crime Junkies studio multi-monitor setup">
    <img loading="lazy" src="/images/dm-rain.jpg" alt="David Dean Mauro, host of Cyber Crime Junkies">
    <img loading="lazy" src="/images/speaking-bctc-1.jpg" alt="David Dean Mauro speaking on stage to a live audience">
    <img loading="lazy" src="/images/speaking-bctc-4.jpg" alt="A full room of attendees at a live AI and cybersecurity keynote">
    <img loading="lazy" src="/images/speaking-bctc-5.jpg" alt="David Dean Mauro addressing attendees at a live cyber and AI training">
  </section>
  <section class="ep-strip">
    <img loading="lazy" src="/images/kylie-studio.jpg" alt="Kylie Jaimeson, Executive Producer of Cyber Crime Junkies">
    <div>
      <h2>Kylie Jaimeson</h2>
      <p>Executive Producer, Cyber Crime Junkies</p>
    </div>
  </section>
  <section class="speaking-banner">
  <img loading="lazy" src="/images/speaking-gallery-3.jpg" alt="David Dean Mauro speaking to a live audience">
  <div class="speaking-banner-overlay">
   <h2>We perform live in person and virtually turning true crime stories into entertaining education. Your employees can take action on the same day.</h2>
    <a class="buy-now-btn" href="mailto:DMauro@NetGainIT.com">Book David Dean to Speak</a>
  </div>
</section>
<section class="home-studio-row">
  <img loading="lazy" src="/images/speaking-new-2.jpg" alt="David Dean Mauro speaking at a live cybersecurity training">
  <img loading="lazy" src="/images/speaking-new-1.jpg" alt="David Dean Mauro presenting to business leaders">
  <img loading="lazy" src="/images/speaking-new-3.jpg" alt="Executives attending a Cyber Crime Junkies live training">
</section>
<section class="chaos-strip">
  <h2>The Chaos Brief</h2>
  <p>Join over 10,000 leaders who subscribe.</p>
  <div class="lane-btns chaos-btns">
    <a class="buy-now-btn" href="https://chaosbrief.substack.com/">Subscribe on Substack</a>
    <a class="buy-now-btn lane-btn-alt" href="https://www.linkedin.com/newsletters/the-chaos-brief-6941459114879311872/">Subscribe on LinkedIn</a>
  </div>
  <p class="chaos-guides"><a href="/resources">Free guides: AI prompts, AI governance, and the Moving Target checklist</a></p>
</section>
</main>
{footer()}
</body>
</html>"""


def render_episodes_index(episodes):
    title = "All Episodes | Cyber Crime Junkies"
    desc = "Every Cyber Crime Junkies episode organized by topic: ransomware, social engineering, AI security, CMMC, and small business defense."

    for ep in episodes:
        ep["_hubs"] = classify_episode(ep)

    hub_sections = ""
    for hub in TOPIC_HUBS:
        matches = [ep for ep in episodes if hub["slug"] in ep["_hubs"]][:6]
        if not matches:
            continue
        cards = "\n".join(
            f"""<a class="episode-card" href="/episode/{ep['slug']}">
  <h3>{html.escape(ep['title'])}</h3>
  <p class="episode-meta">{ep['pub_date_display']}</p>
</a>""" for ep in matches
        )
        hub_sections += f"""<section class="hub-section" id="{hub['slug']}">
  <h2>{hub['label']}</h2>
  <p class="hub-desc">{hub['description']}</p>
  <div class="episode-grid">{cards}</div>
</section>"""

    rows = "\n".join(
        f"""<li><a href="/episode/{ep['slug']}">{html.escape(ep['title'])}</a> <span class="episode-meta">{ep['pub_date_display']}</span></li>"""
        for ep in episodes
    )

    hub_nav = " &middot; ".join(f'<a href="#{h["slug"]}">{h["label"]}</a>' for h in TOPIC_HUBS)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{base_head(title, desc, "/episodes")}
</head>
<body>
{nav()}
<main class="episodes-index">
  <section class="episodes-hero">
    <img loading="lazy" src="/images/dean-studio.jpg" alt="Dean Mauro recording Cyber Crime Junkies in studio" class="hero-img">
    <div class="episodes-hero-text">
      <h1>All Episodes</h1>
      <p>True crime stories, cybersecurity, and AI &mdash; organized by topic below, or browse everything newest first.</p>
      <p class="hub-jump">{hub_nav}</p>
    </div>
  </section>

  <section class="hack-or-hype-feature">
    <img loading="lazy" src="/images/hack-or-hype.png" alt="Hack or Hype segment on Cyber Crime Junkies">
    <div>
      <h2>Segment: Hack or Hype</h2>
      <p>A recurring bit where guests call out real threats versus overhyped headlines &mdash; watch for it across recent episodes.</p>
    </div>
  </section>

  {hub_sections}

  <section class="team-strip">
    <img loading="lazy" src="/images/team-graphic.png" alt="Cyber Crime Junkies team: Dean Mauro, Kylie Jaimeson, Dr. Sergio Sanchez, Mike Acerra" class="team-graphic-img">
  </section>

  <section class="behind-scenes">
    <img loading="lazy" src="/images/riverside-session.png" alt="Recording a Cyber Crime Junkies interview">
    <p class="hub-desc">Behind the scenes recording an episode.</p>
  </section>

  <section class="all-episodes">
    <h2>All Episodes, Newest First</h2>
    <ul class="episode-list">{rows}</ul>
  </section>
</main>
{footer()}
</body>
</html>"""


def render_static_page(slug, title_tag, desc, h1, content_html):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{base_head(title_tag, desc, f"/{slug}" if slug else "/", PAGE_SCHEMA.get(slug, ""))}
</head>
<body>
{nav()}
<main class="static-page">
  <h1>{h1}</h1>
  {content_html}
</main>
{footer()}
</body>
</html>"""


ABOUT_CONTENT = """
<img loading="lazy" src="/images/about-studio-wide.jpg" alt="The Cyber Crime Junkies studio: bookshelves, the Moving Target trilogy, and an FBI cap" class="about-wide-img">

<p class="about-lead">Ever notice the people hit hardest by cybercrime are rarely careless?</p>
<p>They are busy. They are trusting. They never thought they were worth the trouble.</p>
<p>That is the whole business model.</p>
<p>Cybercrime is organized crime. It runs on quotas, shift schedules and affiliate programs, and it picks targets the way any business picks customers. Easiest first.</p>
<p><strong>Cyber Crime Junkies</strong> is a true crime podcast and YouTube show about cybercrime and AI security, hosted by David Dean Mauro. We explain how the crimes actually happen, in plain language, so you stop being the easy one.</p>
<p>There are three ways in.</p>

<h2>Organizations &amp; Leaders</h2>
<p>Live and virtual cyber and AI awareness training for small and mid-sized businesses and healthcare teams.</p>
<p>Every session is built on real crimes, told as stories. Your people walk out knowing what to do that same day.</p>
<p class="lane-btns"><a class="buy-now-btn" href="/speaking">Find Out More</a> <a class="buy-now-btn lane-btn-alt" href="mailto:cybercrimejunkies@gmail.com">Contact David Dean Today</a></p>

<h2>Podcast Listeners &amp; Viewers</h2>
<p>9 seasons. 400+ interviews.</p>
<p>Federal agents, ransomware negotiators, and the people who just found out, in plain language. New episodes every week on YouTube and wherever you get your podcasts.</p>
<p class="lane-btns"><a class="buy-now-btn" href="/episodes">Start Listening</a></p>

<h2>Newsletter &amp; Books</h2>
<p>The Chaos Brief lands every week on LinkedIn and Substack. Join over 10,000 leaders who subscribe.</p>
<p>The Moving Target Trilogy turns four years and 400+ interviews into three nonfiction cybercrime thrillers. Book 3, The Ghost and the Machine, is out now.</p>
<p class="lane-btns"><a class="buy-now-btn" href="/book-series">Start With Book 1</a> <a class="buy-now-btn lane-btn-alt" href="/chaos-brief-newsletter">Get the Chaos Brief</a></p>

<h2>Who is behind it</h2>
<div class="about-hero">
  <img loading="lazy" src="/images/dean-noir.jpg" alt="David Dean Mauro, host of Cyber Crime Junkies" class="about-hero-img">
  <div>
    <p>David Dean Mauro spent decades as a trial lawyer. Today he is VP of Strategic Growth at NetGain Technologies, a Top 250 managed security service provider (SOC 2 Type II certified, operating since 1984).</p>
    <p>He is a member of FBI InfraGard, a partnership between the FBI and the private sector to protect critical infrastructure, and the author of the Moving Target Trilogy.</p>
    <p>Kylie Jaimeson is the show's Executive Producer. Dr. Sergio Sanchez and Mike Acerra round out the team.</p>
  </div>
</div>
<img loading="lazy" src="/images/team-graphic.png" alt="Cyber Crime Junkies team: Dean Mauro, Kylie Jaimeson, Dr. Sergio Sanchez, Mike Acerra" class="about-wide-img">

<h2>On the road</h2>
<img loading="lazy" src="/images/dean-speaking.png" alt="Dean Mauro speaking at industry conferences" class="about-wide-img">
<p>Dean speaks at industry conferences and community workshops on cybersecurity, AI governance, and business risk.</p>

<div class="about-shelf-row">
  <img loading="lazy" src="/images/about-shelf-1.jpg" alt="Cyber Crime Junkies studio shelf">
  <img loading="lazy" src="/images/about-shelf-2.jpg" alt="Cyber Crime Junkies studio shelf, FDNY and NYPD">
</div>

<h2>A note on names</h2>
<p>The host publishes as <strong>Dean Mauro</strong>. "David Dean Mauro" appears as a legal-name variant on some podcast directories and older episode credits.</p>

<p class="about-close">Be a moving target.</p>
"""

RESOURCES_CONTENT = """
<p>Free guides and tools for small business leaders navigating cybersecurity and AI risk. Enter your email to unlock each download.</p>
<div class="resource-grid">
  <div class="resource-card">
    <img loading="lazy" src="/images/resource-ai-prompt-guide.jpg" alt="AI Prompt Guide cover" class="book-cover-img">
    <h3>AI Prompt Guide</h3>
    <p>Sanitize the prompt before you type it. Get the output you wanted the first time. Force the model to flag
    what it invented. Four parts, an AI privacy checklist, and the prompts worth saving once and reusing forever.</p>
    <form name="ai-prompt-guide" method="POST" data-netlify="true" action="/resources/ai-prompt-guide-thank-you/">
      <input type="hidden" name="form-name" value="ai-prompt-guide">
      <input type="email" name="email" placeholder="Your email" required>
      <button type="submit" class="buy-now-btn">Get the Guide</button>
    </form>
  </div>
  <div class="resource-card">
  <img loading="lazy" src="/images/resource-ai-governance-guide.jpg" alt="AI Governance and Personal Set Up Guide cover" class="book-cover-img">
    <h3>AI Governance &amp; Personal Set Up Guide</h3>
    <p>What to do and not do with AI at work, how to set up AI to teach you anything, the most common governance gaps,
    and a full governance checklist for leadership teams.</p>
    <form name="ai-governance-guide" method="POST" data-netlify="true" action="/resources/ai-governance-guide-thank-you/">
      <input type="hidden" name="form-name" value="ai-governance-guide">
      <input type="email" name="email" placeholder="Your email" required>
      <button type="submit" class="buy-now-btn">Get the Guide</button>
    </form>
  </div>
  <div class="resource-card">
  <img loading="lazy" src="/images/resource-camouflage-checklist.jpg" alt="Moving Target Camouflage Checklist cover" class="book-cover-img">
    <h3>Moving Target Camouflage Checklist</h3>
    <p>The full checklist from the book on one page: password managers, LinkedIn exposure, people-search
    removal, verifying vendors, and the family code word. Ten actions, no jargon.</p>
    <form name="camouflage-checklist" method="POST" data-netlify="true" action="/resources/camouflage-checklist-thank-you/">
      <input type="hidden" name="form-name" value="camouflage-checklist">
      <input type="email" name="email" placeholder="Your email" required>
      <button type="submit" class="buy-now-btn">Get the Checklist</button>
    </form>
  </div>
  <div class="resource-card">
  <img loading="lazy" src="/images/resource-ai-starter-kit.jpg" alt="AI Starter Kit cover" class="book-cover-img">
    <h3>AI Starter Kit</h3>
    <p>For anyone starting out with AI. Set it up safely so your work data does not become training data, personalize
    it so every output sounds like you wrote it, and get it to teach you anything one step at a time.</p>
    <form name="ai-starter-kit" method="POST" data-netlify="true" action="/resources/ai-starter-kit-thank-you/">
      <input type="hidden" name="form-name" value="ai-starter-kit">
      <input type="email" name="email" placeholder="Your email" required>
      <button type="submit" class="buy-now-btn">Get the Starter Kit</button>
    </form>
  </div>
  
</div>

"""

THANK_YOU_PAGES = {
    "ai-prompt-guide-thank-you": {
        "title": "Thanks — Your AI Prompt Guide Is Ready | Cyber Crime Junkies",
        "h1": "Thanks — here's your guide",
        "file": "/files/ai-prompt-guide.pdf",
        "label": "AI Prompt Guide",
    },
    "ai-governance-guide-thank-you": {
        "title": "Thanks — Your AI Governance Guide Is Ready | Cyber Crime Junkies",
        "h1": "Thanks — here's your guide",
        "file": "/files/ai-governance-guide.pdf",
        "label": "AI Governance &amp; Personal Set Up Guide",
    },
    "camouflage-checklist-thank-you": {
        "title": "Thanks — Your Camouflage Checklist Is Ready | Cyber Crime Junkies",
        "h1": "Thanks — here's your checklist",
        "file": "/files/camouflage-checklist.pdf",
        "label": "Moving Target Camouflage Checklist",
    },"ai-starter-kit-thank-you": {
        "title": "Thanks — Your AI Starter Kit Is Ready | Cyber Crime Junkies",
        "h1": "Thanks — here's your starter kit",
        "file": "/files/ai-starter-kit.pdf",
        "label": "AI Starter Kit",
    },
}

BOOK_SERIES_CONTENT = """
<img loading="lazy" src="/images/book-collage.png" alt="Moving Target Trilogy by Dean Mauro, #1 Amazon Hot New Release" class="book-hero-img">
<p>The Moving Target Trilogy &mdash; nonfiction cybercrime thrillers based on 400+ interviews over four years.</p>
<div class="book-shelf-row">
  <img loading="lazy" src="/images/book-shelf-wide.jpg" alt="Moving Target books on studio shelf">
  <img loading="lazy" src="/images/book-shelf-closeup.jpg" alt="Moving Target: Art of Online Camouflage and The Obedient Machine">
</div>
<div class="book-grid">
  <div class="book-card">
    <img loading="lazy" src="/images/book1-cover.png" alt="Book 1: Art of Online Camouflage cover" class="book-cover-img">
    <h3>Book 1: Art of Online Camouflage</h3>
    <p>Stevie Parker did everything right. Good career. Growing company. A private equity deal on the horizon. She was smart, capable, and completely unaware she had already been selected. Not hacked. Selected.</p>
    <p>Available in paperback, hardcover, Kindle, and audiobook.</p>
    <p><strong>Only $17.76 Exclusive Hardcover. Special Offer &mdash; Limited Time 30% off.</strong></p>
    <a class="buy-now-btn" href="https://shop.ingramspark.com/b/084?params=d0YQ1pYtxeBRmSQLHLb9uT4aOliPrEuDSfOjQgpXQP9">Exclusive Copy</a>
  </div>
  <div class="book-card">
    <img loading="lazy" src="/images/book2-cover.png" alt="Book 2: Obedient Machine cover" class="book-cover-img">
    <h3>Book 2: Obedient Machine</h3>
    <p>Stevie survived Book One. She got skeptical. She stopped being the easiest target on the street. Then her company adopted AI and had to learn a completely different lesson. AI is not evil. It is obedient. It does exactly what you tell it to do &mdash; and exactly what you fail to tell it not to do.</p>
    <p>Available in paperback, hardcover, Kindle, and audiobook.</p>
    <p><strong>Only $17.76 Exclusive Hardcover. Special Offer &mdash; Limited Time 30% off.</strong></p>
    <a class="buy-now-btn" href="https://shop.ingramspark.com/b/084?params=S3F9zWWMC2y2eYiTmUGP91Owy9AUVG4zbLa6NwuX3cl">Exclusive Copy</a>
  </div>
  <div class="book-card">
    <img loading="lazy" src="/images/book3-cover.png" alt="Book 3: The Ghost and the Machine cover" class="book-cover-img">
    <h3>Book 3: The Ghost and the Machine</h3>
    <p>Stevie already knows she is a target. This book is about what she does about it. The most dangerous thing you can be right now is findable.</p>
    <p>Available now in paperback, hardcover, Kindle, and audiobook.</p>
    <a class="buy-now-btn" href="https://a.co/d/027LCoh6">Buy Now</a>
  </div>
</div>
<p><a class="buy-now-btn" href="/files/david-dean-mauro-media-kit.pdf" download>Download Media Kit (PDF)</a></p>
"""

CONTACT_CONTENT = """
<p>Reach out about workshops, speaking, podcast guesting, or press.</p>
<p>Email: <a href="mailto:cybercrimejunkies@gmail.com">cybercrimejunkies@gmail.com</a></p>
<p>Press and event planners: <a href="/files/david-dean-mauro-media-kit.pdf" download>download the media kit (PDF)</a></p>
"""
SPEAKING_CONTENT = """
<img loading="lazy" src="/images/speaking-hero.jpg" alt="David Dean Mauro speaking on stage" class="book-hero-img">
<div class="about-hero">
  <img loading="lazy" src="/images/speaking-gallery-2.jpg" alt="David Dean Mauro speaking at a leadership summit" class="speaking-lead-img">
  <div>
    <p>Before Cyber Crime Junkies, David Dean Mauro spent decades as a trial lawyer. He hosts the podcast, sits on FBI InfraGard, serves as VP of Strategic Growth at NetGain Technologies, and wrote the Moving Target trilogy. He has delivered live cyber and AI awareness trainings to organizations across North America and sat across from federal agents, ransomware negotiators, and people who just found out.</p>
    <p>His talks bring courtroom instinct into the boardroom. No jargon. No fear-mongering. Just the real mechanics of how criminals pick their targets, and how to stop being one.</p>
    <p><a class="buy-now-btn" href="/files/david-dean-mauro-media-kit.pdf" download>Download Media Kit (PDF)</a></p>
  </div>
</div>
<h2>Speaking Topics</h2>
<ul>
  <li>The Invisibility Fallacy &mdash; why "we're too small to be a target" gets SMBs breached</li>
  <li>AI Is Obedient, Not Evil &mdash; AI governance for organizations moving fast</li>
  <li>Inside the Business of Ransomware &mdash; what negotiators and victims actually see</li>
  <li>The Human Firewall &mdash; social engineering and the psychology of the click</li>
  <li>Healthcare Under Fire &mdash; protecting patient data and patient lives from cybercrime</li>
  <li>Move. They Miss. &mdash; building a moving-target security culture for SMB leaders</li>
</ul>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-gallery-1.jpg" alt="David Dean Mauro speaking at an industry conference">
  </div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-new-1.jpg" alt="David Dean Mauro presenting to a live audience">
  <img loading="lazy" src="/images/speaking-new-2.jpg" alt="David Dean Mauro speaking at the Graphic Media Alliance Encore event">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-new-3.jpg" alt="Executives attending a Cyber Crime Junkies live training session">
  <img loading="lazy" src="/images/speaking-new-4.jpg" alt="Attendee photographing a slide during a live cyber training">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-new-5.jpg" alt="Business leaders listening during a live cybersecurity training">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-gallery-3.jpg" alt="David Dean Mauro on stage before a large audience">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-bctc-1.jpg" alt="David Dean Mauro speaking on stage at Bluegrass Community and Technical College">
  <img loading="lazy" src="/images/speaking-bctc-4.jpg" alt="A full room of attendees at a live AI and cybersecurity keynote">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-bctc-2.jpg" alt="David Dean Mauro at the podium during an AI awareness keynote">
  <img loading="lazy" src="/images/speaking-bctc-3.jpg" alt="David Dean Mauro presenting on AI risk to business leaders">
</div>
<div class="about-shelf-row">
  <img loading="lazy" src="/images/speaking-bctc-5.jpg" alt="David Dean Mauro addressing attendees at a live cyber and AI training">
</div><img loading="lazy" src="/images/speaking-portrait.jpg" alt="David Dean Mauro, author and host" class="about-hero-img">
<p class="lane-btns"><a class="buy-now-btn" href="mailto:DMauro@NetGainIT.com">Book David Dean to Speak</a> <a class="buy-now-btn lane-btn-alt" href="/files/david-dean-mauro-media-kit.pdf" download>Download Media Kit (PDF)</a></p>
"""
NEWSLETTER_CONTENT = """
<img loading="lazy" src="/images/chaos-brief-night.jpg" alt="A car idling on a rain-soaked city street at night" class="book-hero-img">
<p><strong>Join over 10,000 leaders who subscribe.</strong> Weekly cybercrime and AI stories, straight to your inbox.</p>
<p>Subscribe on <a href="https://www.linkedin.com/newsletters/the-chaos-brief-6941459114879311872/">LinkedIn</a> or <a href="https://chaosbrief.substack.com/">Substack</a>.</p>
<div class="resource-grid">
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-9.jpg" alt="The Safe Opened Itself cover" class="book-cover-img">
    <p class="episode-meta">November 04, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/safe-opened-itself-binance-david-dean-mauro-t8kff/" target="_blank" rel="noopener">The Safe Opened Itself | Binance</a></h3>
    <p>The largest theft in recorded history did not involve a stolen password or a broken lock. It involved a valid signature.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-10.jpg" alt="AI the Siren cover" class="book-cover-img">
    <p class="episode-meta">October 20, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/siren-blares-ai-powered-cybercrime-now-targeting-smaller-mauro-1xkjc/" target="_blank" rel="noopener">The Siren Blares. AI-Powered Cybercrime Now Targeting Smaller Organizations.</a></h3>
    <p>A national security veteran explains why ransomware gangs now run like corporations, and who they&#39;re targeting.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-8.jpg" alt="Moving Target Book 3, Ghost and the Machine cover" class="book-cover-img">
    <p class="episode-meta">October 08, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/eleven-words-nobody-could-answer-david-dean-mauro-femfe/" target="_blank" rel="noopener">Eleven Words Nobody Could Answer</a></h3>
    <p>The expensive problems are the ones with no line item, because nobody had invented the category yet. Meet Stevie Parker.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-7.jpg" alt="The Confession cover: an empty chair with a microphone on a dark stage" class="book-cover-img">
    <p class="episode-meta">September 24, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/confession-ai-leaders-claim-world-should-afraid-theyre-mauro-nr3we/" target="_blank" rel="noopener">The Confession. AI Leaders Claim We Should Be Afraid. What's Coming Next.</a></h3>
    <p>Ever notice how the warning and the sales pitch keep arriving in the same envelope?</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-6.png" alt="AI Goes Rogue cover" class="book-cover-img">
    <p class="episode-meta">August 05, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/ai-agents-dont-need-evil-just-access-without-governance-mauro-jbhve/" target="_blank" rel="noopener">AI Agents Don't Need to Be Evil. Just Access Without Governance.</a></h3>
    <p>An AI agent does exactly what you connect it to. Nobody told it what not to touch.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-1.png" alt="OSINT Unmasked cover" class="book-cover-img">
    <p class="episode-meta">July 20, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/osint-unmasked-ethical-hacker-who-traced-anonymous-one-mauro-gvg3e/" target="_blank" rel="noopener">OSINT Unmasked: The Ethical Hacker Who Traced an Anonymous Cybercriminal in One Hour</a></h3>
    <p>How ethical hacker Mishaal Khan traced an anonymous cybercriminal in one hour using only public data, no malware, no dark web.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-2.png" alt="EY Data Breach 2026 cover" class="book-cover-img">
    <p class="episode-meta">July 19, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/ey-data-breach-2026-what-filings-confirm-hide-do-next-mauro-9qphe/" target="_blank" rel="noopener">EY Data Breach 2026: What the Filings Confirm, What They Hide, and What To Do Next</a></h3>
    <p>What the EY breach filings confirm, what they hide, and what leaders should do next, including passport scans, tax filings, and a missecured support-ticket platform.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-3.png" alt="CMMC Just Hit Pause cover" class="book-cover-img">
    <p class="episode-meta">July 14, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/cmmc-just-hit-pause-your-primes-didnt-get-memo-david-dean-mauro-t0wte/" target="_blank" rel="noopener">CMMC Just Hit Pause. Your Primes Didn't Get the Memo.</a></h3>
    <p>What changed on July 13, what stayed the same, and why the "we can relax" crowd faces an expensive wake-up call.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-4.png" alt="The Data Breach Always Ends the Same Way cover" class="book-cover-img">
    <p class="episode-meta">July 13, 2026</p>
    <h3><a href="https://www.linkedin.com/pulse/data-breach-always-ends-same-way-until-doesnt-david-dean-mauro-7tsle/" target="_blank" rel="noopener">The Data Breach Always Ends the Same Way. Until It Doesn't.</a></h3>
    <p>How data-breach stories usually end, and why this one breaks the mold in The Moving Target Trilogy.</p>
  </div>
  <div class="resource-card">
    <img loading="lazy" src="/images/newsletter-5.png" alt="How One Phone Call Stopped a Million-Dollar Heist cover" class="book-cover-img">
    <p class="episode-meta">July 08, 2026</p>
    <h3><a href="https://www.linkedin.com/newsletters/the-chaos-brief-6941459114879311872/" target="_blank" rel="noopener">How One Phone Call Stopped a Million-Dollar Heist</a></h3>
    <p>The attack was already inside. Thirty seconds of training bought everything. Why the smartest people in the room are the ones who get fooled.</p>
  </div>
</div>
"""
PRIVACY_CONTENT = """
<h2>Privacy Policy</h2>
<p>Last updated: 2026</p>
<p>Cyber Crime Junkies ("we," "us," or "our") operates cybercrimejunkies.com. This policy explains what information we collect, how we use it, and what rights you have over it.</p>
<h2>Information We Collect</h2>
<p>When you contact us through our website form, we collect your name and email address. If you subscribe to the Chaos Brief newsletter, we collect your email address. We do not sell this information to anyone.</p>
<h2>Third-Party Services</h2>
<p>Our site uses the following third-party services, each with their own privacy practices: Buzzsprout hosts our podcast audio. Netlify hosts our website, with the site built from a GitHub repository. YouTube hosts our video content. Substack and LinkedIn host our newsletter. Each of these services may collect usage data independently.</p>
<h2>Analytics</h2>
<p>We may collect basic, anonymized traffic data to understand how visitors use the site. This data does not identify you personally.</p>
<h2>Cookies</h2>
<p>Our website may use cookies to function properly. You can disable cookies in your browser settings, though some site features may not work as a result.</p>
<h2>Your Rights</h2>
<p>You may request to see, correct, or delete any personal information we hold about you. To do so, contact us at the email address listed on our Contact page.</p>
<h2>Children's Privacy</h2>
<p>This site is not directed at children under 13. We do not knowingly collect information from children.</p>
<h2>Changes to This Policy</h2>
<p>We may update this policy as our site evolves. Changes will be posted on this page with an updated date.</p>
<h2>Contact</h2>
<p>For privacy-related questions, contact us at cybercrimejunkies@gmail.com</p>
"""

GUEST_POLICY_CONTENT = """
<p>Effective Date: June 2026 | cybercrimejunkies.com</p>
<p>Thank you for appearing on Cyber Crime Junkies. Before we record, please read this policy. It is short, plain, and fair. If you have questions, email us before your session.</p>
<h2>What You're Agreeing To</h2>
<p>By participating in a Cyber Crime Junkies recording session, you grant Cyber Crime Junkies and its host Dean Mauro a perpetual, royalty-free, worldwide license to use your name, voice, likeness, and the content of your interview. That license covers all current and future media formats including audio, video, short-form clips, transcripts, and written summaries.</p>
<h2>How Your Appearance May Be Used</h2>
<p>Your interview may be published as a full podcast episode, a short-form clip, a YouTube video, a social media post, a newsletter feature, or a written recap. We may edit for length, clarity, and pacing. We will not misrepresent your words or take statements out of context in a way that changes their meaning.</p>
<h2>What You Own</h2>
<p>You retain all rights to your own intellectual property, including any proprietary frameworks, methodologies, or published works you discuss. Appearing on CCJ does not transfer ownership of your ideas or content to us. All video, audio and imagery used for the podcast, newsletter and future discussion created by us are owned exclusively by us.</p>
<h2>Promotion and Sharing</h2>
<p>We encourage you to share your episode. We will provide you with a shareable link, cover art, and clip assets when available. You may promote your appearance on any channel.</p>
<h2>Content Standards</h2>
<p>Cyber Crime Junkies covers cybersecurity, AI risk, and organized cybercrime for business audiences. Guests are expected to present information in good faith, disclose any material conflicts of interest, and avoid making false or defamatory claims about individuals or organizations. We reserve the right to decline to publish any recording, in whole or in part, if it does not meet our editorial standards or creates legal exposure.</p>
<h2>No Compensation</h2>
<p>Guest appearances are unpaid unless otherwise agreed in writing before the session.</p>
<h2>No Endorsement</h2>
<p>Appearing on Cyber Crime Junkies does not constitute an endorsement by David Dean Mauro, Cyber Crime Junkies or NetGain Technologies of your products, services, or organization, unless explicitly stated on air or in writing.</p>
<h2>Questions</h2>
<p>Contact us at: cybercrimejunkies@gmail.com</p>
<p>Cyber Crime Junkies is produced by <strong>David Dean Mauro | Cyber Crime Junkies</strong></p>
"""

def render_sitemap(episodes):
    urls = ["", "/about", "/book-series", "/resources", "/episodes", "/contact", "/chaos-brief-newsletter", "/privacy-policy", "/guest-policy", "/speaking"]
    entries = "\n".join(f"  <url><loc>{SITE_URL}{u}</loc></url>" for u in urls)
    ep_entries = "\n".join(
        f"  <url><loc>{SITE_URL}/episode/{e['slug']}</loc>" + (f"<lastmod>{e['pub_date'].strftime('%Y-%m-%d')}</lastmod>" if e['pub_date'] else "") + "</url>"
        for e in episodes)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{entries}
{ep_entries}
</urlset>"""


def render_llms_txt(episodes):
    lines = [
        "# Cyber Crime Junkies",
        "",
        f"> {SHOW_DESCRIPTION}",
        "",
        "## Three ways in",
        f"- [Organizations and leaders: live cyber and AI training]({SITE_URL}/speaking)",
        f"- [Podcast listeners and viewers: all episodes by topic]({SITE_URL}/episodes)",
        f"- [Newsletter and books: the Moving Target Trilogy]({SITE_URL}/book-series)",
        f"- [The Chaos Brief newsletter]({SITE_URL}/chaos-brief-newsletter)",
        f"- [Free guides]({SITE_URL}/resources)",
        f"- [About the show and host]({SITE_URL}/about)",
        "",
        "## Latest episodes",
    ]
    for e in episodes[:20]:
        lines.append(f"- [{e['title']}]({SITE_URL}/episode/{e['slug']}): {truncate(e['summary_plain'], 160)}")
    lines += ["", f"Contact: cybercrimejunkies@gmail.com", f"Podcast feed: {RSS_URL}", ""]
    return "\n".join(lines)


ROBOTS = f"""User-agent: *
Allow: /
Disallow: /*?v=
Sitemap: {SITE_URL}/sitemap.xml
"""

STYLE_CSS = """
:root { --navy:#12233d; --blue:#3f6fa3; --red:#E3262E; --red-dark:#B71C23; --red-bright:#FF4A4A; --bg:#0d1420; --text:#e8edf3; --muted:#9fb0c3; }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust:100%; text-size-adjust:100%; }
img, iframe, video { max-width:100%; }
img { height:auto; }
body { margin:0; overflow-x:hidden; font-family: 'Segoe UI', Arial, sans-serif; background:var(--bg); color:var(--text); line-height:1.6; }
a { color:#7eb2d0; text-decoration:none; }
a:hover { text-decoration:underline; }
.banner { background:var(--navy); color:#fff; text-align:center; padding:10px; font-size:14px; }
.nav { display:flex; align-items:center; gap:20px; padding:16px 24px; background:var(--navy); flex-wrap:wrap; }
.nav .brand { font-weight:bold; font-size:20px; color:#fff; margin-right:auto; }
main { max-width:1000px; margin:0 auto; padding:32px 20px; }
.hero h1 { font-size:2.2rem; }
.episode-grid, .resource-grid, .book-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:20px; margin:24px 0; }
.episode-card, .resource-card, .book-card { background:#16233a; padding:16px; border-radius:8px; }
.episode-meta { color:var(--muted); font-size:0.85rem; }
.answer-block { background:#16233a; padding:16px; border-left:4px solid var(--blue); border-radius:4px; }
.chapters ul { list-style:none; padding:0; }
.chapters .ts { color:var(--muted); display:inline-block; width:60px; }
.episode-list { list-style:none; padding:0; }
.episode-list li { padding:10px 0; border-bottom:1px solid #223349; display:flex; justify-content:space-between; }
.site-footer { background:var(--navy); text-align:left; padding:40px 24px; color:var(--muted); font-size:0.85rem; }
.speaking-banner { position:relative; border-radius:10px; overflow:hidden; margin:32px 0; }
.speaking-banner img { width:100%; height:340px; object-fit:cover; display:block; }
.speaking-banner-overlay { position:absolute; top:0; left:0; height:100%; width:60%; display:flex; flex-direction:column; justify-content:center; padding:32px; background:linear-gradient(90deg, rgba(18,35,61,0.95) 40%, rgba(18,35,61,0) 100%); }
.speaking-banner-overlay h2 { color:#fff; font-size:1.6rem; line-height:1.3; margin-bottom:20px; }
.footer-columns { display:flex; gap:40px; flex-wrap:wrap; max-width:1000px; margin:0 auto 24px; }
.footer-col { flex:1; min-width:160px; }
.footer-col h4 { color:#fff; margin-bottom:12px; }
.footer-col a { display:block; color:var(--muted); margin-bottom:8px; }
audio { width:100%; margin:16px 0; }
.logo-img { height:32px; width:32px; object-fit:cover; border-radius:6px; vertical-align:middle; margin-right:8px; }
.episodes-hero { display:flex; gap:24px; align-items:center; background:#16233a; border-radius:10px; padding:24px; margin-bottom:32px; flex-wrap:wrap; }
.episodes-hero .hero-img { width:220px; height:220px; object-fit:cover; border-radius:10px; }
.episodes-hero-text h1 { margin-top:0; }
.hub-jump a { margin-right:4px; }
.hub-section { margin:40px 0; }
.hub-section h2 { border-bottom:2px solid var(--blue); padding-bottom:8px; }
.hub-desc { color:var(--muted); max-width:700px; }
.team-strip { display:flex; gap:24px; margin:40px 0; flex-wrap:wrap; }
.team-member { text-align:center; }
.team-member img { width:120px; height:120px; object-fit:cover; border-radius:50%; }
.team-member p { color:var(--muted); font-size:0.9rem; margin-top:8px; }
.all-episodes { margin-top:40px; }
.hero-img-home { width:160px; height:160px; object-fit:cover; border-radius:10px; float:left; margin-right:16px; margin-bottom:12px; }
.hero-img-home + .hero-img-home { margin-right:24px; }
@media (max-width:700px) { .hero-img-home { width:130px; height:130px; margin-right:12px; } }
.hero { overflow:auto; }
.about-hero { display:flex; gap:24px; align-items:flex-start; flex-wrap:wrap; margin-bottom:32px; }
.about-hero-img { width:240px; height:240px; object-fit:cover; border-radius:10px; }
.about-wide-img { width:100%; max-width:800px; border-radius:10px; margin:16px 0; display:block; }
.about-team-row { display:flex; align-items:center; gap:20px; margin:24px 0; }
.about-team-img { width:100px; height:100px; object-fit:cover; border-radius:50%; }
.book-hero-img { width:100%; max-width:900px; border-radius:10px; margin-bottom:16px; display:block; }
.hack-or-hype-feature { display:flex; gap:20px; align-items:center; background:#16233a; border-radius:10px; padding:16px; margin:24px 0; flex-wrap:wrap; }
.hack-or-hype-feature img { width:280px; border-radius:8px; }
.hack-or-hype-feature h2 { margin-top:0; }
.behind-scenes { margin:40px 0; }
.behind-scenes img { max-width:500px; width:100%; border-radius:10px; display:block; }
.book-cover-img { width:100%; max-width:220px; border-radius:6px; margin-bottom:12px; }
.buy-now-btn { display:inline-block; margin-top:10px; padding:10px 18px; background:var(--red); color:#fff; border-radius:6px; font-weight:bold; }
.buy-now-btn:hover { background:var(--red-dark); text-decoration:none; }
.trailer-section { margin:32px 0; }
.video-embed { position:relative; width:100%; max-width:700px; padding-bottom:39.375%; height:0; overflow:hidden; border-radius:10px; }
.video-embed iframe { position:absolute; top:0; left:0; width:100%; height:100%; border:0; border-radius:10px; }
.watch-youtube-link { display:inline-block; margin-top:10px; color:var(--muted); font-size:0.9rem; }
.resource-card form { margin-top:auto; padding-top:12px; display:flex; flex-direction:column; gap:8px; }
.resource-grid .resource-card { display:flex; flex-direction:column; }
.resource-card input[type=email] { padding:10px; border-radius:6px; border:1px solid #2a3b56; background:#0d1420; color:var(--text); }
.resource-card button.buy-now-btn { border:none; cursor:pointer; font-size:1rem; }
.about-shelf-row { display:flex; gap:16px; margin:24px 0; flex-wrap:wrap; align-items:flex-start; }
.about-shelf-row img { width:100%; max-width:380px; border-radius:10px; flex:1; min-width:280px; }
.team-graphic-img { width:100%; max-width:900px; border-radius:10px; display:block; margin:0 auto; }
.home-studio-row { display:flex; gap:16px; margin:24px 0; flex-wrap:wrap; }
.home-studio-row img { width:100%; max-width:340px; height:240px; object-fit:cover; border-radius:10px; flex:1; min-width:260px; }
.book-shelf-row { display:flex; gap:16px; margin:24px 0 32px; flex-wrap:wrap; }
.book-shelf-row img { width:100%; max-width:420px; border-radius:10px; flex:1; min-width:280px; }
.buzzsprout-player { max-width:700px; margin:24px 0; }
h1, h2 { font-family:'Anton', Impact, 'Haettenschweiler', 'Arial Narrow Bold', sans-serif; font-weight:400; letter-spacing:0.5px; text-transform:uppercase; line-height:1.15; }
.hero h1 { font-size:2.8rem; margin-bottom:8px; }
.home-studio-grid { display:grid; grid-template-columns:1fr 1fr; gap:16px; margin:24px 0; }
.home-studio-grid img { width:100%; height:260px; object-fit:cover; border-radius:10px; display:block; }
.proof-band { position:relative; margin:8px 0 28px; left:50%; margin-left:-50vw; width:100vw; box-sizing:border-box; background:var(--red); padding:16px 24px; text-align:center; box-shadow:inset 0 -3px 0 rgba(0,0,0,.28); }
.proof-band span { font-family:'Anton', Impact, 'Arial Narrow Bold', Arial, sans-serif; font-weight:700; font-size:clamp(13px,1.4vw,19px); letter-spacing:1.2px; text-transform:uppercase; color:#FFFFFF; line-height:1.7; white-space:nowrap; }
.proof-band .dot { color:#1A2235; padding:0 12px; opacity:.8; }
.proof-band .full { display:flex; flex-wrap:wrap; justify-content:center; align-items:center; }
.proof-band .sm { display:none; }
.speaking-banner-overlay .buy-now-btn { align-self:flex-start; }
@media (max-width:700px) { .home-studio-grid { grid-template-columns:1fr; } .home-studio-grid img { height:220px; } .proof-band { padding:13px 14px; } .proof-band .full { display:none; } .proof-band .sm { display:flex; flex-wrap:wrap; justify-content:center; align-items:center; } .proof-band .dot { padding:0 7px; } .speaking-banner img { height:440px; } .speaking-banner-overlay { width:100%; padding:22px; background:linear-gradient(180deg, rgba(18,35,61,0.95) 60%, rgba(18,35,61,0.7) 100%); } .speaking-banner-overlay h2 { font-size:1.15rem; margin-bottom:18px; } }
.episode-card h3 { color:#ffffff; }
.episode-card p { color:#7eb2d0; }
.speaking-lead-img { width:100%; max-width:380px; border-radius:10px; }
.episode-card .episode-meta { color:var(--muted); }
.nav a.active { color:var(--red-bright); border-bottom:2px solid var(--red-bright); padding-bottom:3px; text-decoration:none; }
.nav a.nav-cta { background:var(--red); color:#fff; padding:8px 16px; border-radius:6px; font-weight:bold; }
.nav a.nav-cta:hover { background:var(--red-dark); text-decoration:none; }
.nav a.nav-cta.active { border-bottom:none; padding-bottom:8px; color:#fff; }
.lanes { display:grid; grid-template-columns:repeat(3, 1fr); gap:20px; margin:8px 0 40px; }
.lane-card { background:#16233a; border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }
.lane-card img { width:100%; height:220px; object-fit:cover; object-position:center 25%; display:block; }
.lane-card img.lane-img-stage { object-position:center 45%; }
.lane-card img.lane-img-studio { object-position:center 30%; }
.lane-card img.lane-img-books { object-position:center center; }
.lane-body { padding:18px; display:flex; flex-direction:column; flex:1; }
.lane-body .lane-tag { color:var(--red-bright); text-transform:uppercase; letter-spacing:1px; font-size:0.8rem; font-weight:bold; margin:0 0 6px; }
.lane-body h2 { font-size:1.5rem; margin:0 0 10px; }
.lane-body p { color:var(--muted); margin:0 0 14px; }
.lane-btns { margin-top:auto; display:flex; gap:10px; flex-wrap:wrap; }
.lane-btns .buy-now-btn { margin-top:0; }
.lane-btn-alt { background:transparent; border:2px solid var(--red); }
.lane-btn-alt:hover { background:var(--red); }
.ep-strip { display:flex; gap:24px; align-items:center; background:#16233a; border-radius:10px; padding:20px; margin:32px 0; flex-wrap:wrap; }
.ep-strip img { width:200px; height:200px; object-fit:cover; border-radius:10px; }
.ep-strip h2 { margin:0 0 4px; }
.ep-strip p { margin:0; color:var(--muted); }
.chaos-strip { background:#16233a; border-radius:10px; padding:28px 24px; margin:32px 0; text-align:center; }
.chaos-strip h2 { margin:0 0 6px; }
.chaos-strip p { color:var(--muted); margin:0 0 16px; }
.chaos-btns { justify-content:center; }
.chaos-strip .chaos-guides { margin:16px 0 0; }
.hero-full { position:relative; left:50%; margin-left:-50vw; width:100vw; margin-top:-32px; height:clamp(420px, 41.7vw, 720px); background-color:var(--bg); background-image:linear-gradient(90deg, rgba(13,20,32,0.88) 0%, rgba(13,20,32,0.55) 42%, rgba(13,20,32,0) 62%), url('/images/dm-hero-office.jpg'); background-size:cover, cover; background-position:center, 70% center; background-repeat:no-repeat; display:flex; align-items:center; }
.hero-inner { width:100%; padding:0 0 0 7vw; }
.hero-headline { font-family:'Montserrat', 'Arial Black', Arial, sans-serif; font-weight:800; text-transform:uppercase; letter-spacing:0; font-size:clamp(22px, 2.45vw, 50px); line-height:1.15; color:#fff; margin:0 0 18px; white-space:nowrap; padding-top:0.9em; text-shadow:0 2px 12px rgba(0,0,0,0.6); }
.hero-headline .swap { position:relative; display:inline-block; white-space:nowrap; }
.hero-headline del { color:#fff; text-decoration:line-through; text-decoration-color:var(--red); text-decoration-thickness:0.2em; }
.hero-headline ins { position:absolute; left:50%; bottom:72%; transform:translateX(-50%) rotate(-4deg); font-family:'Permanent Marker', 'Brush Script MT', cursive; font-weight:400; color:var(--red-bright); text-decoration:none; font-size:1.1em; white-space:nowrap; }
.hero-red { color:var(--red-bright); }
.hero-headline .m-br { display:none; }
.hero-sub { color:#dfe6ee; font-size:clamp(15px, 1.15vw, 19px); max-width:520px; margin:0; text-shadow:0 1px 8px rgba(0,0,0,0.7); }
@media (max-width:700px) { .hero-full { height:auto; display:block; padding:28px 0 330px; background-image:linear-gradient(180deg, var(--bg) 0%, var(--bg) 42%, rgba(13,20,32,0) 62%), url('/images/dm-hero-office.jpg'); background-size:100% 100%, auto 380px; background-position:0 0, 78% 100%; } .hero-headline { white-space:normal; font-size:28px; padding-top:0; } .hero-headline .m-br { display:inline; } .hero-headline .swap { margin-top:1.1em; } .hero-inner { padding:0 20px; } .hero-sub { font-size:15px; } }
.featured-video { margin:8px auto 40px; max-width:860px; text-align:center; }
.featured-video .video-embed { max-width:860px; padding-bottom:56.25%; margin:0 auto; }
.lanes-banner { position:relative; left:50%; margin-left:-50vw; width:100vw; height:clamp(260px, 30vw, 460px); margin-top:8px; margin-bottom:28px; background:#0d1420 url('/images/lanes-tollbooth.jpg') center 47.5% / cover no-repeat; }
.lanes-heading { position:absolute; left:50%; top:47.5%; transform:translate(-50%, -50%); margin:0; text-align:center; color:#fff; white-space:nowrap; font-size:clamp(20px, 4.2vw, 64px); letter-spacing:1px; }
.lane-top-btn { display:block; background:var(--red); color:#fff; text-align:center; font-family:'Anton', Impact, 'Arial Narrow Bold', sans-serif; font-size:1.45rem; letter-spacing:1px; text-transform:uppercase; line-height:1.2; padding:18px 12px; }
.lane-top-btn:hover { background:var(--red-dark); text-decoration:none; }
.about-lead { font-size:1.35rem; color:#fff; font-weight:bold; }
.about-close { font-family:'Anton', Impact, sans-serif; font-size:1.8rem; text-transform:uppercase; color:var(--red-bright); margin-top:32px; }
.static-page .lane-btns { display:flex; gap:10px; flex-wrap:wrap; }
.nav-links { display:flex; align-items:center; gap:20px; flex-wrap:wrap; }
.nav-toggle { display:none; }
@media (max-width:800px) {
  .lanes { grid-template-columns:1fr; }
  .banner { font-size:13px; padding:8px 12px; }
  .nav { padding:12px 16px; gap:0; }
  .nav .brand { font-size:18px; }
  .nav-toggle { display:flex; flex-direction:column; justify-content:center; gap:5px; width:44px; height:44px; padding:0; margin-left:12px; background:transparent; border:1px solid rgba(255,255,255,0.3); border-radius:8px; cursor:pointer; }
  .nav-toggle span { display:block; width:22px; height:2px; margin:0 auto; background:#fff; border-radius:2px; }
  .nav-links { display:none; width:100%; flex-direction:column; align-items:stretch; gap:0; padding-top:10px; }
  .nav.open .nav-links { display:flex; }
  .nav-links a { padding:13px 4px; font-size:1.05rem; border-top:1px solid rgba(255,255,255,0.08); }
  .nav-links a.active { border-bottom:none; padding-bottom:13px; }
  .nav-links a.nav-cta { margin-top:10px; text-align:center; border-top:none; }
}
@media (max-width:700px) {
  main { padding:32px 16px; }
  .episode-list li { flex-direction:column; gap:2px; }
  .lane-top-btn { font-size:1.25rem; padding:16px 12px; }
  .ep-strip { padding:16px; }
  .ep-strip img { width:100%; height:auto; max-width:360px; aspect-ratio:1 / 1; }
  .about-hero-img { width:100%; height:auto; max-width:360px; aspect-ratio:1 / 1; }
  .hack-or-hype-feature img { width:100%; }
  .episodes-hero { padding:16px; }
  .footer-columns { gap:24px; }
  .site-footer { padding:32px 16px; }
  .speaking-banner-overlay .buy-now-btn { align-self:stretch; text-align:center; }
}"""
STYLE_HREF = "/style." + hashlib.sha1(STYLE_CSS.encode("utf-8")).hexdigest()[:10] + ".css"


def copy_images():
    import shutil
    src = "static/images"
    dst = f"{OUT_DIR}/images"
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
        for fname in os.listdir(src):
            shutil.copyfile(f"{src}/{fname}", f"{dst}/{fname}")

    fsrc = "static/files"
    fdst = f"{OUT_DIR}/files"
    if os.path.isdir(fsrc):
        os.makedirs(fdst, exist_ok=True)
        for fname in os.listdir(fsrc):
            shutil.copyfile(f"{fsrc}/{fname}", f"{fdst}/{fname}")


def render_thank_you_page(slug, info):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{base_head(info['title'], f"Download your {info['label']}.", f"/resources/{slug}", noindex=True)}
</head>
<body>
{nav()}
<main class="static-page">
  <h1>{info['h1']}</h1>
  <p>Your download is ready.</p>
  <a class="buy-now-btn" href="{info['file']}" download>Download {info['label']}</a>
</main>
{footer()}
</body>
</html>"""


def main():
    os.makedirs(f"{OUT_DIR}/episode", exist_ok=True)
    copy_images()
    PAGE_SCHEMA.update({"about": about_schema(), "book-series": books_schema()})

    print("Fetching RSS feed...")
    xml_bytes = fetch_feed()
    episodes = parse_episodes(xml_bytes)
    print(f"Parsed {len(episodes)} episodes.")

    with open(f"{OUT_DIR}/index.html", "w", encoding="utf-8") as f:
        f.write(render_homepage(episodes))

    with open(f"{OUT_DIR}/episodes.html", "w", encoding="utf-8") as f:
        f.write(render_episodes_index(episodes))
    os.makedirs(f"{OUT_DIR}/episodes", exist_ok=True)
    with open(f"{OUT_DIR}/episodes/index.html", "w", encoding="utf-8") as f:
        f.write(render_episodes_index(episodes))

    for ep in episodes:
        path = f"{OUT_DIR}/episode/{ep['slug']}.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_episode_page(ep))
        # also write as directory/index.html so /episode/<slug> works without .html
        d = f"{OUT_DIR}/episode/{ep['slug']}"
        os.makedirs(d, exist_ok=True)
        with open(f"{d}/index.html", "w", encoding="utf-8") as f:
            f.write(render_episode_page(ep))

    os.makedirs(f"{OUT_DIR}/about", exist_ok=True)
    with open(f"{OUT_DIR}/about/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("about", "About | Cyber Crime Junkies",
                                    "What Cyber Crime Junkies is, who it serves, and the three ways in: training for leaders, the podcast, and the newsletter and books.",
                                    "About Cyber Crime Junkies", ABOUT_CONTENT))

    os.makedirs(f"{OUT_DIR}/resources", exist_ok=True)
    with open(f"{OUT_DIR}/resources/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("resources", "Free Cybersecurity & AI Resources | Cyber Crime Junkies",
                                    "Free guides on cybersecurity basics, AI governance, and ransomware response for small business.",
                                    "Resources", RESOURCES_CONTENT))

    for slug, info in THANK_YOU_PAGES.items():
        os.makedirs(f"{OUT_DIR}/resources/{slug}", exist_ok=True)
        with open(f"{OUT_DIR}/resources/{slug}/index.html", "w", encoding="utf-8") as f:
            f.write(render_thank_you_page(slug, info))

    os.makedirs(f"{OUT_DIR}/book-series", exist_ok=True)
    with open(f"{OUT_DIR}/book-series/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("book-series", "The Moving Target Trilogy | Cyber Crime Junkies",
                                    "Nonfiction cybercrime thrillers by Dean Mauro, based on 400+ interviews.",
                                    "The Moving Target Trilogy", BOOK_SERIES_CONTENT))

    os.makedirs(f"{OUT_DIR}/contact", exist_ok=True)
    with open(f"{OUT_DIR}/contact/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("contact", "Contact | Cyber Crime Junkies",
                                    "Contact Cyber Crime Junkies about live cyber and AI training, keynotes, podcast guest spots, or press. Email cybercrimejunkies@gmail.com.",
                                    "Contact Us", CONTACT_CONTENT))
    os.makedirs(f"{OUT_DIR}/privacy-policy", exist_ok=True)
    with open(f"{OUT_DIR}/privacy-policy/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("privacy-policy", "Privacy Policy | Cyber Crime Junkies",
                                     "How Cyber Crime Junkies and cybercrimejunkies.com collect, use, and protect your information, including forms, analytics, and cookies.",
                                     "Privacy Policy", PRIVACY_CONTENT))

    os.makedirs(f"{OUT_DIR}/guest-policy", exist_ok=True)
    with open(f"{OUT_DIR}/guest-policy/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("guest-policy", "Podcast Guest Policy | Cyber Crime Junkies",
                                     "Podcast Guest Policy for Cyber Crime Junkies. What guests agree to before recording.",
                                     "Podcast Guest Policy", GUEST_POLICY_CONTENT))
    os.makedirs(f"{OUT_DIR}/chaos-brief-newsletter", exist_ok=True)
    os.makedirs(f"{OUT_DIR}/speaking", exist_ok=True)
    with open(f"{OUT_DIR}/speaking/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("speaking", "Public Speaking | Cyber Crime Junkies",
                                     "Book Dean Mauro to speak on cybersecurity and AI governance for SMB and healthcare leaders.",
                                     "Public Speaking", SPEAKING_CONTENT))
    with open(f"{OUT_DIR}/chaos-brief-newsletter/index.html", "w", encoding="utf-8") as f:
        f.write(render_static_page("chaos-brief-newsletter", "The Chaos Brief Newsletter | Cyber Crime Junkies",
                                    "Weekly cybersecurity and AI true crime stories, straight to your inbox.",
                                    "The Chaos Brief Newsletter", NEWSLETTER_CONTENT))

    with open(f"{OUT_DIR}/sitemap.xml", "w", encoding="utf-8") as f:
        f.write(render_sitemap(episodes))

    with open(f"{OUT_DIR}/llms.txt", "w", encoding="utf-8") as f:
        f.write(render_llms_txt(episodes))

    with open(f"{OUT_DIR}/robots.txt", "w", encoding="utf-8") as f:
        f.write(ROBOTS)

    with open(f"{OUT_DIR}{STYLE_HREF}", "w", encoding="utf-8") as f:
        f.write(STYLE_CSS)

    with open(f"{OUT_DIR}/style.css", "w", encoding="utf-8") as f:
        f.write(STYLE_CSS)

    print(f"Build complete: {len(episodes)} episode pages + homepage + core pages written to {OUT_DIR}/")


if __name__ == "__main__":
    main()
