"""Music business tools: money, rights and release operations for artists, labels and
publishers.

| tool                 | technique                                                             |
|----------------------|-----------------------------------------------------------------------|
| royalty_splits       | publishing (writer/publisher shares, co-pub and admin deals) + master |
|                      | splits, distributor fee, advance recoupment waterfall                 |
| streaming_revenue    | per-platform per-stream rate ranges, label/distributor cuts,          |
|                      | publishing estimate, streams needed for an income target              |
| release_planner      | backward-scheduled release campaign (DSP pitch windows, pre-save,     |
|                      | single waterfall), budget split, calendar (.ics) export               |
| catalog_valuation    | age-based decay curves per track, DCF + market multiple, sensitivity, |
|                      | concentration risk                                                    |
| tour_planner         | guarantee / door-split / versus deals, merch, travel by great-circle  |
|                      | distance, per-show P&L and break-even sell-through                    |
| sync_license_quote   | indicative fee ranges by media, use, duration, term, territory, tier; |
|                      | MFN between master and publishing sides, clearance checklist          |

All figures are deterministic estimates from published industry rules of thumb; the rate
tables are deliberately overridable because platforms and markets change.
"""

from __future__ import annotations

import datetime as dt
import math
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import Field, model_validator

from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput


def _r(x: float, n: int = 2) -> float:
    return round(float(x), n)


# ============================================================================ royalty splits
class Writer(ToolInput):
    name: str = Field(min_length=1, max_length=120, description="Songwriter name.")
    share_pct: float = Field(gt=0, le=100, description="Share of the composition, %.")
    publisher: str = Field(default="", max_length=120,
                           description="Their publisher; blank = self-published.")
    publisher_keeps_pct: float = Field(default=100, ge=0, le=100,
                                       description="Part of the publisher's share the "
                                                   "publisher keeps: 100 traditional deal, "
                                                   "50 co-publishing, 10-25 admin deal.")


class MasterParty(ToolInput):
    name: str = Field(min_length=1, max_length=120, description="Label, artist, producer.")
    share_pct: float = Field(gt=0, le=100, description="Share of master income, %.")
    unrecouped_advance: float = Field(default=0, ge=0, le=1e10,
                                      description="Advance still to recoup from this party's "
                                                  "earnings.")


class RoyaltyInput(ToolInput):
    master_revenue: float = Field(ge=0, le=1e11, description="Master income this period "
                                                             "(streams, downloads, physical), "
                                                             "after the store's cut.")
    publishing_revenue: float = Field(default=0, ge=0, le=1e11,
                                      description="Mechanical + performance + other "
                                                  "publishing income this period.")
    sync_master_fee: float = Field(default=0, ge=0, le=1e10,
                                   description="Sync fee for the master side.")
    sync_publishing_fee: float = Field(default=0, ge=0, le=1e10,
                                       description="Sync fee for the publishing side.")
    distributor_fee_pct: float = Field(default=0, ge=0, le=50,
                                       description="Distributor / aggregator commission on "
                                                   "master income, %.")
    writers: list[Writer] = Field(min_length=1, max_length=30,
                                  description="Composition split sheet.")
    master_parties: list[MasterParty] = Field(min_length=1, max_length=30,
                                              description="Who shares master income.")

    @model_validator(mode="after")
    def _sums(self) -> RoyaltyInput:
        for label, parts in (("writer", self.writers), ("master", self.master_parties)):
            total = sum(p.share_pct for p in parts)
            if abs(total - 100) > 0.01:
                raise ValueError(f"{label} shares add up to {total:g}%, not 100%")
        return self


class PartyPayout(ToolOutput):
    name: str
    roles: list[str]
    writer_income: float
    publisher_income: float
    master_income: float
    gross: float
    recouped: float
    payable: float
    advance_remaining: float


class RoyaltyOutput(ToolOutput):
    total_income: float
    distributor_fee: float
    writer_pool: float
    publisher_pool: float
    master_pool: float
    parties: list[PartyPayout]
    insights: list[str]


class RoyaltySplitsTool(Tool[RoyaltyInput, RoyaltyOutput]):
    name = "royalty_splits"
    description = ("Split a song's income between everyone with a claim: writers and their "
                   "publishers (traditional, co-publishing or admin deals; writer's share vs "
                   "publisher's share), master owners after the distributor fee, sync fees, "
                   "and advance recoupment. Returns what each party is owed and can be paid "
                   "now.")
    input_model = RoyaltyInput
    output_model = RoyaltyOutput
    category = "music"

    async def run(self, args: RoyaltyInput, ctx: ToolContext) -> RoyaltyOutput:
        return split_royalties(args)


def split_royalties(a: RoyaltyInput) -> RoyaltyOutput:
    parties: dict[str, dict[str, float | set[str]]] = {}

    def party(name: str) -> dict[str, float | set[str]]:
        key = name.strip()
        if key.lower() not in {k.lower() for k in parties}:
            parties[key] = {"roles": set(), "writer": 0.0, "publisher": 0.0, "master": 0.0,
                            "advance": 0.0}
        return next(v for k, v in parties.items() if k.lower() == key.lower())

    pub_total = a.publishing_revenue + a.sync_publishing_fee
    writer_pool = pub_total / 2
    publisher_pool = pub_total / 2
    for w in a.writers:
        share = w.share_pct / 100
        p = party(w.name)
        p["roles"].add("writer")  # type: ignore[union-attr]
        p["writer"] += writer_pool * share  # type: ignore[operator]
        pub_part = publisher_pool * share
        keep = pub_part * w.publisher_keeps_pct / 100 if w.publisher else 0.0
        p["publisher"] += pub_part - keep  # type: ignore[operator]
        if w.publisher and keep:
            pp = party(w.publisher)
            pp["roles"].add("publisher")  # type: ignore[union-attr]
            pp["publisher"] += keep  # type: ignore[operator]
        elif not w.publisher:
            p["roles"].add("self-published")  # type: ignore[union-attr]
    fee = a.master_revenue * a.distributor_fee_pct / 100
    master_pool = a.master_revenue - fee + a.sync_master_fee
    for m in a.master_parties:
        p = party(m.name)
        p["roles"].add("master")  # type: ignore[union-attr]
        p["master"] += master_pool * m.share_pct / 100  # type: ignore[operator]
        p["advance"] += m.unrecouped_advance  # type: ignore[operator]
    out: list[PartyPayout] = []
    for name, p in parties.items():
        writer, pub, mas = (float(p["writer"]), float(p["publisher"]),  # type: ignore[arg-type]
                            float(p["master"]))  # type: ignore[arg-type]
        adv = float(p["advance"])  # type: ignore[arg-type]
        # Advances recoup from master earnings only (cross-collateralising publishing is a
        # separate, usually resisted, contract term).
        recouped = min(adv, mas)
        gross = writer + pub + mas
        out.append(PartyPayout(name=name, roles=sorted(p["roles"]),  # type: ignore[arg-type]
                               writer_income=_r(writer), publisher_income=_r(pub),
                               master_income=_r(mas), gross=_r(gross), recouped=_r(recouped),
                               payable=_r(gross - recouped),
                               advance_remaining=_r(adv - recouped)))
    out.sort(key=lambda x: -x.gross)
    total = a.master_revenue + pub_total + a.sync_master_fee
    tips = []
    unrec = [o for o in out if o.advance_remaining > 0]
    for o in unrec:
        tips.append(f"{o.name} is still unrecouped by {o.advance_remaining:,.2f}: master "
                    "royalties go to the advance until it is repaid.")
    trad = [w for w in a.writers if w.publisher and w.publisher_keeps_pct >= 100]
    if trad:
        tips.append(f"{len(trad)} writer(s) on traditional deals keep only the writer's share "
                    "(50% of publishing). Co-publishing would give them 75%.")
    if a.distributor_fee_pct >= 15:
        tips.append(f"Distributor fee {a.distributor_fee_pct:g}% costs {fee:,.2f} this period; "
                    "flat-fee distributors charge nothing per stream.")
    tips.append("Register the split sheet with each writer's PRO and the MLC (US) or local "
                "mechanical society, or the publishing money sits unclaimed.")
    return RoyaltyOutput(total_income=_r(total), distributor_fee=_r(fee),
                         writer_pool=_r(writer_pool), publisher_pool=_r(publisher_pool),
                         master_pool=_r(master_pool), parties=out, insights=tips)


# ============================================================================ streaming revenue
# USD per stream to the rights holder (low, typical, high), widely reported 2024-25 ranges.
RATES: dict[str, tuple[float, float, float]] = {
    "spotify": (0.0024, 0.0033, 0.0048),
    "apple_music": (0.0056, 0.0070, 0.0100),
    "amazon_music": (0.0030, 0.0040, 0.0050),
    "youtube_music": (0.0010, 0.0020, 0.0080),
    "youtube_content_id": (0.0003, 0.0007, 0.0015),
    "tidal": (0.0090, 0.0125, 0.0130),
    "deezer": (0.0040, 0.0064, 0.0080),
    "tiktok": (0.0002, 0.0004, 0.0010),
    "soundcloud": (0.0025, 0.0032, 0.0045),
    "pandora": (0.0011, 0.0013, 0.0020),
}
# Publishing (mechanical + performance) roughly adds this fraction of the master payout.
PUBLISHING_RATIO = 0.28


class StreamLine(ToolInput):
    platform: Literal["spotify", "apple_music", "amazon_music", "youtube_music",
                      "youtube_content_id", "tidal", "deezer", "tiktok", "soundcloud",
                      "pandora", "other"] = Field(description="Platform.")
    monthly_streams: float = Field(ge=0, le=1e11, description="Streams per month.")
    rate_override: float | None = Field(default=None, gt=0, le=0.1,
                                        description="Your actual USD per stream, if known "
                                                    "(from distributor statements).")


class StreamingInput(ToolInput):
    platforms: list[StreamLine] = Field(min_length=1, max_length=12,
                                        description="Monthly streams by platform.")
    artist_master_share_pct: float = Field(default=100, ge=0, le=100,
                                           description="Artist's share of master income: "
                                                       "100 independent, ~15-25 label deal, "
                                                       "50 net-profit deal.")
    distributor_fee_pct: float = Field(default=0, ge=0, le=50,
                                       description="Distributor commission, %.")
    writer_share_pct: float = Field(default=100, ge=0, le=100,
                                    description="Artist's share of the songwriting, % (0 if "
                                                "they did not write).")
    include_publishing: bool = Field(default=True,
                                     description="Add an estimate of publishing royalties.")
    target_monthly_income: float | None = Field(default=None, gt=0, le=1e9,
                                                description="Income goal per month, to "
                                                            "compute the streams needed.")
    tracks_in_catalog: int | None = Field(default=None, ge=1, le=100_000,
                                          description="Released tracks, for Spotify's "
                                                      "1,000-streams-a-year threshold.")


class PlatformRevenue(ToolOutput):
    platform: str
    monthly_streams: float
    rate_used: float
    gross_low: float
    gross_typical: float
    gross_high: float
    share_pct: float


class StreamingOutput(ToolOutput):
    platforms: list[PlatformRevenue]
    gross_monthly: float
    gross_range: list[float]
    to_artist_master: float
    to_artist_publishing: float
    artist_monthly: float
    artist_annual: float
    effective_rate_per_stream: float
    streams_needed_for_target: float | None
    insights: list[str]


class StreamingRevenueTool(Tool[StreamingInput, StreamingOutput]):
    name = "streaming_revenue"
    description = ("Estimate streaming income by platform (Spotify, Apple Music, YouTube, "
                   "Amazon, TikTok and more) with low/typical/high per-stream rates, then what "
                   "actually reaches the artist after label share, distributor fee and "
                   "publishing, and the monthly streams needed to hit an income goal.")
    input_model = StreamingInput
    output_model = StreamingOutput
    category = "music"

    async def run(self, args: StreamingInput, ctx: ToolContext) -> StreamingOutput:
        return streaming_revenue(args)


def streaming_revenue(a: StreamingInput) -> StreamingOutput:
    rows: list[PlatformRevenue] = []
    for line in a.platforms:
        lo, typ, hi = RATES.get(line.platform, (0.002, 0.003, 0.005))
        if line.rate_override:
            lo = typ = hi = line.rate_override
        rows.append(PlatformRevenue(platform=line.platform, monthly_streams=line.monthly_streams,
                                    rate_used=typ, gross_low=_r(line.monthly_streams * lo),
                                    gross_typical=_r(line.monthly_streams * typ),
                                    gross_high=_r(line.monthly_streams * hi), share_pct=0))
    gross = sum(r.gross_typical for r in rows)
    for r in rows:
        r.share_pct = _r(100 * r.gross_typical / gross, 1) if gross else 0.0
    rows.sort(key=lambda r: -r.gross_typical)
    keep = (1 - a.distributor_fee_pct / 100) * a.artist_master_share_pct / 100
    master = gross * keep
    pub = gross * PUBLISHING_RATIO * a.writer_share_pct / 100 if a.include_publishing else 0.0
    artist = master + pub
    streams = sum(line.monthly_streams for line in a.platforms)
    eff = artist / streams if streams else 0.0
    needed = a.target_monthly_income / eff if a.target_monthly_income and eff else None
    tips = []
    if streams:
        tips.append(f"Effective {eff * 1000:.2f} USD per 1,000 streams to the artist across "
                    "this platform mix.")
    if needed:
        mult = needed / streams if streams else 0
        tips.append(f"{a.target_monthly_income:,.0f}/month needs about {needed:,.0f} monthly "
                    f"streams at this mix ({mult:.1f}x today).")
    top = rows[0] if rows else None
    if top and top.share_pct > 70:
        tips.append(f"{top.platform} is {top.share_pct:.0f}% of income: concentration risk if "
                    "its rates or algorithm change.")
    if a.tracks_in_catalog:
        spot = sum(line.monthly_streams for line in a.platforms if line.platform == "spotify")
        per_track = spot * 12 / a.tracks_in_catalog
        if per_track < 1000:
            tips.append(f"Spotify average {per_track:,.0f} streams per track per year: tracks "
                        "under 1,000 a year earn nothing there since 2024.")
    if a.artist_master_share_pct < 30:
        tips.append(f"On a {a.artist_master_share_pct:g}% royalty the label keeps "
                    f"{gross - gross * a.artist_master_share_pct / 100:,.0f} of "
                    f"{gross:,.0f} master income; royalties also recoup any advance first.")
    tips.append("Rates are typical published ranges and vary by country, subscription mix "
                "and year; use your distributor's statements for exact figures.")
    lo = sum(r.gross_low for r in rows)
    hi = sum(r.gross_high for r in rows)
    return StreamingOutput(platforms=rows, gross_monthly=_r(gross), gross_range=[_r(lo),
                                                                                 _r(hi)],
                           to_artist_master=_r(master), to_artist_publishing=_r(pub),
                           artist_monthly=_r(artist), artist_annual=_r(artist * 12),
                           effective_rate_per_stream=_r(eff, 6),
                           streams_needed_for_target=_r(needed, 0) if needed else None,
                           insights=tips)


# ============================================================================ release planner
class ReleaseInput(ToolInput):
    release_date: dt.date = Field(description="Planned release date (YYYY-MM-DD). Fridays are "
                                           "the global release day.")
    title: str = Field(min_length=1, max_length=120, description="Release title.")
    release_type: Literal["single", "ep", "album"] = Field(default="single",
                                                           description="Format.")
    focus_singles: int = Field(default=0, ge=0, le=6,
                               description="Singles released before an EP/album.")
    music_video: bool = Field(default=False, description="A music video is planned.")
    budget: float | None = Field(default=None, gt=0, le=1e9,
                                 description="Marketing budget, optional.")
    today: dt.date | None = Field(default=None, description="Planning date; defaults to today "
                                                         "(UTC).")


class Milestone(ToolOutput):
    date: dt.date
    weeks_out: float
    task: str
    owner: str
    status: Literal["done window passed", "due soon", "upcoming"]


class BudgetLine(ToolOutput):
    item: str
    amount: float
    share_pct: float


class ReleaseOutput(ToolOutput):
    title: str
    release_date: dt.date
    weekday: str
    days_until: int
    milestones: list[Milestone]
    budget: list[BudgetLine]
    ics: str
    insights: list[str]


class ReleasePlannerTool(Tool[ReleaseInput, ReleaseOutput]):
    name = "release_planner"
    description = ("Plan a music release campaign backwards from the release date: mastering, "
                   "artwork, distributor delivery, the Spotify editorial pitch window, "
                   "pre-saves, press, video, focus-single waterfall for EPs and albums, "
                   "post-release pushes, a marketing budget split and a calendar file.")
    input_model = ReleaseInput
    output_model = ReleaseOutput
    category = "music"

    async def run(self, args: ReleaseInput, ctx: ToolContext) -> ReleaseOutput:
        return plan_release(args)


def plan_release(a: ReleaseInput) -> ReleaseOutput:
    today = a.today or datetime.now(UTC).date()
    rd = a.release_date
    big = a.release_type != "single"
    steps: list[tuple[int, str, str]] = [  # days relative to release, task, owner
        (-70 if big else -56, "Final mixes approved", "Artist / producer"),
        (-56 if big else -42, "Mastering delivered (WAV 24-bit, ISRCs assigned)", "Mastering"),
        (-49 if big else -38, "Artwork final (3000x3000 px, no URLs or logos)", "Design"),
        (-42 if big else -35, "Split sheet signed; register work with PRO and publisher",
         "Writers"),
        (-35 if big else -28, "Upload to distributor (lyrics, credits, ISRC/UPC)", "Label"),
        (-28 if big else -24, "Pitch to Spotify editorial (needs 7+ days; aim 4 weeks)",
         "Label"),
        (-28 if big else -21, "Press release and EPK to blogs, radio, playlist curators",
         "PR"),
        (-21 if big else -14, "Pre-save / pre-add campaign live", "Marketing"),
        (-14, "Teaser content: 3-5 short clips for TikTok, Reels, Shorts", "Content"),
        (-7, "Ads creative and audiences ready; schedule release-day posts", "Marketing"),
        (-1, "Release-eve livestream or listening party", "Artist"),
        (0, f"RELEASE DAY: {a.title}", "Everyone"),
        (2, "Thank-you post; share early playlist adds", "Artist"),
        (7, "Week-one report: saves, skip rate, playlist adds; adjust ads", "Label"),
        (14, "Second content wave (acoustic, behind the scenes, lyric video)", "Content"),
        (28, "Campaign review; pitch the next single", "Label"),
    ]
    if a.music_video:
        steps += [(-49, "Music video shoot", "Video"), (-21, "Video edit locked", "Video"),
                  (7 if not big else 0, "Music video premiere", "Video")]
    if big and a.focus_singles:
        for k in range(a.focus_singles):
            steps.append((-35 * (a.focus_singles - k), f"Focus single {k + 1} out (Friday)",
                          "Label"))
    ms: list[Milestone] = []
    for off, task, owner in steps:
        d = rd + timedelta(days=off)
        fixed_day = "Friday" in task or "RELEASE" in task
        if not fixed_day and d.weekday() >= 5:  # move weekend admin work to the Friday
            d -= timedelta(days=d.weekday() - 4)
        status: Literal["done window passed", "due soon", "upcoming"] = (
            "done window passed" if d < today else "due soon" if (d - today).days <= 7
            else "upcoming")
        ms.append(Milestone(date=d, weeks_out=_r(-off / 7, 1), task=task, owner=owner,
                            status=status))
    ms.sort(key=lambda m: m.date)
    budget: list[BudgetLine] = []
    if a.budget:
        split = [("Paid social ads", 0.35), ("Content production", 0.25),
                 ("PR and playlist pitching", 0.2), ("Pre-save and fan capture", 0.05),
                 ("Contingency", 0.15)]
        if a.music_video:
            split = [("Music video", 0.3), ("Paid social ads", 0.3),
                     ("Content production", 0.15), ("PR and playlist pitching", 0.15),
                     ("Contingency", 0.1)]
        budget = [BudgetLine(item=i, amount=_r(a.budget * s), share_pct=_r(100 * s, 0))
                  for i, s in split]
    days = (rd - today).days
    tips = []
    if rd.weekday() != 4:
        nxt = rd + timedelta(days=(4 - rd.weekday()) % 7)
        tips.append(f"{rd:%A} release: streaming charts and New Music Friday playlists "
                    f"count from Friday. Consider {nxt.isoformat()}.")
    late = [m for m in ms if m.status == "done window passed" and m.date < rd]
    if late:
        tips.append(f"{len(late)} milestone(s) are already past (e.g. '{late[-1].task}'): "
                    "compress the plan or move the date; editorial playlists need the "
                    "upload at least 7 days before release.")
    if days < 0:
        tips.append("The release date is in the past; this is a post-release plan.")
    if big and not a.focus_singles:
        tips.append("Albums and EPs perform better with 2-3 focus singles 4-6 weeks apart "
                    "before release day.")
    ics = _ics(a.title, ms)
    return ReleaseOutput(title=a.title, release_date=rd, weekday=f"{rd:%A}", days_until=days,
                         milestones=ms, budget=budget, ics=ics, insights=tips)


def _ics(title: str, ms: list[Milestone]) -> str:
    def esc(t: str) -> str:
        return (t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
                .replace("\n", " "))

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Jarvis//Release planner//EN"]
    for i, m in enumerate(ms):
        lines += ["BEGIN:VEVENT", f"UID:release-{i}-{m.date:%Y%m%d}@jarvis", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{m.date:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{m.date + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{esc(title)}: {esc(m.task)}",
                  f"DESCRIPTION:Owner: {esc(m.owner)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ============================================================================ catalog valuation
class CatalogTrack(ToolInput):
    title: str = Field(min_length=1, max_length=120, description="Track or work title.")
    annual_revenue: float = Field(ge=0, le=1e10, description="Net income over the last 12 "
                                                             "months.")
    release_year: int = Field(ge=1900, le=2100, description="Year first released.")


class CatalogInput(ToolInput):
    tracks: list[CatalogTrack] = Field(min_length=1, max_length=500,
                                       description="Tracks with trailing-12-month income.")
    rights: Literal["master", "publishing", "both"] = Field(default="both",
                                                            description="Rights for sale.")
    discount_rate_pct: float = Field(default=10, ge=3, le=30,
                                     description="Buyer's discount rate, %.")
    horizon_years: int = Field(default=10, ge=3, le=30,
                               description="Explicit forecast years before the terminal "
                                           "value.")
    current_year: int | None = Field(default=None, ge=1990, le=2100,
                                     description="Valuation year; defaults to this year.")


class CatalogYear(ToolOutput):
    year: int
    revenue: float
    discounted: float


class CatalogOutput(ToolOutput):
    ttm_revenue: float
    dcf_value: float
    multiple_value_range: list[float]
    blended_value: float
    implied_multiple: float
    weighted_age_years: float
    top_track_share_pct: float
    projection: list[CatalogYear]
    sensitivity: list[dict[str, float]]
    insights: list[str]


class CatalogValuationTool(Tool[CatalogInput, CatalogOutput]):
    name = "catalog_valuation"
    description = ("Value a music catalog (masters, publishing or both) the way buyers do: "
                   "age-based revenue decay per track, discounted cash flow with a terminal "
                   "value, a trailing-revenue multiple range, a blended value, a discount-rate "
                   "sensitivity table and concentration risk.")
    input_model = CatalogInput
    output_model = CatalogOutput
    category = "music"

    async def run(self, args: CatalogInput, ctx: ToolContext) -> CatalogOutput:
        return value_catalog(args)


def decay_rate(age: float) -> float:
    """Typical year-over-year income change by catalog age (front-loaded new releases)."""
    if age < 1:
        return -0.45
    if age < 2:
        return -0.25
    if age < 5:
        return -0.12
    if age < 10:
        return -0.05
    return -0.01


def value_catalog(a: CatalogInput) -> CatalogOutput:
    year = a.current_year or datetime.now(UTC).year
    if any(t.release_year > year for t in a.tracks):
        raise ToolError("A release year is after the valuation year.",
                        code="invalid_arguments")
    ttm = sum(t.annual_revenue for t in a.tracks)
    if ttm <= 0:
        raise ToolError("The catalog has no revenue to value.", code="invalid_arguments")
    r = a.discount_rate_pct / 100

    def project(rate: float) -> tuple[float, list[CatalogYear]]:
        rows, total = [], 0.0
        flows = [t.annual_revenue for t in a.tracks]
        for k in range(1, a.horizon_years + 1):
            flows = [f * (1 + decay_rate(year - t.release_year + k - 1))
                     for f, t in zip(flows, a.tracks, strict=True)]
            cash = sum(flows)
            disc = cash / (1 + rate) ** k
            total += disc
            rows.append(CatalogYear(year=year + k, revenue=_r(cash), discounted=_r(disc)))
        last = sum(flows) * 0.99  # evergreen tail: -1 % a year
        g = -0.01
        terminal = last / (rate - g) / (1 + rate) ** a.horizon_years
        return total + terminal, rows

    dcf, rows = project(r)
    weighted_age = sum((year - t.release_year) * t.annual_revenue for t in a.tracks) / ttm
    base = 8 if weighted_age < 3 else 12 if weighted_age < 10 else 16
    if a.rights == "publishing":
        base += 2  # publishing trades richer: longer copyright life, steadier income
    low, high = ttm * (base - 3), ttm * (base + 4)
    blended = 0.6 * dcf + 0.4 * ttm * base
    top = max(t.annual_revenue for t in a.tracks) / ttm * 100
    sens = []
    for dr in (a.discount_rate_pct - 2, a.discount_rate_pct, a.discount_rate_pct + 2):
        if dr >= 3:
            sens.append({"discount_rate_pct": _r(dr, 1), "dcf_value": _r(project(dr / 100)[0])})
    tips = [f"Trailing revenue {ttm:,.0f}; DCF {dcf:,.0f} ({dcf / ttm:.1f}x), market range "
            f"{base - 3}-{base + 4}x."]
    if top > 40 and len(a.tracks) > 1:
        tips.append(f"One track earns {top:.0f}% of income: buyers discount concentrated "
                    "catalogs.")
    if weighted_age < 2:
        tips.append("Mostly new releases: income typically falls 25-45% a year at first, so "
                    "buyers pay lower multiples until the catalog seasons.")
    elif weighted_age >= 10:
        tips.append("Seasoned evergreen catalog: stable income supports premium multiples.")
    tips.append("Indicative only: real deals adjust for contract terms, reversion rights, "
                "unrecouped balances and sync potential.")
    return CatalogOutput(ttm_revenue=_r(ttm), dcf_value=_r(dcf),
                         multiple_value_range=[_r(low), _r(high)], blended_value=_r(blended),
                         implied_multiple=_r(blended / ttm, 1),
                         weighted_age_years=_r(weighted_age, 1), top_track_share_pct=_r(top, 1),
                         projection=rows, sensitivity=sens, insights=tips)


# ============================================================================ tour planner
class Show(ToolInput):
    city: str = Field(min_length=1, max_length=80, description="City.")
    date: dt.date = Field(description="Show date.")
    capacity: int = Field(ge=1, le=200_000, description="Venue capacity.")
    ticket_price: float = Field(ge=0, le=10_000, description="Average ticket price.")
    expected_sell_through_pct: float = Field(default=70, ge=0, le=100,
                                             description="Expected share of tickets sold, %.")
    deal: Literal["guarantee", "door_split", "versus"] = Field(
        default="versus", description="guarantee (flat fee), door_split (% of net box "
                                      "office) or versus (the higher of the two).")
    guarantee: float = Field(default=0, ge=0, le=1e8, description="Guaranteed fee.")
    door_split_pct: float = Field(default=80, ge=0, le=100,
                                  description="Artist share of box office after venue costs.")
    venue_costs: float = Field(default=0, ge=0, le=1e8,
                               description="Venue expenses deducted before the split.")
    lat: float | None = Field(default=None, ge=-90, le=90, description="Latitude, optional.")
    lon: float | None = Field(default=None, ge=-180, le=180,
                              description="Longitude, optional.")


class TourInput(ToolInput):
    shows: list[Show] = Field(min_length=1, max_length=120, description="Shows in any order.")
    crew_size: int = Field(default=4, ge=0, le=200, description="People travelling incl. "
                                                               "artist.")
    daily_cost_per_person: float = Field(default=120, ge=0, le=5000,
                                         description="Per diem + hotel per person per day.")
    vehicle_cost_per_day: float = Field(default=150, ge=0, le=20_000,
                                        description="Van/bus hire per day.")
    cost_per_km: float = Field(default=0.35, ge=0, le=50,
                               description="Fuel and tolls per km driven.")
    production_cost_per_show: float = Field(default=300, ge=0, le=1e7,
                                            description="Backline, sound, lights per show.")
    merch_spend_per_head: float = Field(default=6, ge=0, le=1000,
                                        description="Average merch spend per attendee.")
    merch_margin_pct: float = Field(default=55, ge=0, le=100,
                                    description="Merch margin after cost of goods, %.")
    agent_commission_pct: float = Field(default=10, ge=0, le=30,
                                        description="Booking agent % of show fees.")
    manager_commission_pct: float = Field(default=15, ge=0, le=30,
                                          description="Manager % of gross show income.")


class ShowPnl(ToolOutput):
    city: str
    date: dt.date
    tickets: int
    box_office: float
    artist_fee: float
    deal_used: str
    merch_profit: float
    travel_km: float | None
    costs: float
    profit: float
    break_even_sell_through_pct: float | None


class TourOutput(ToolOutput):
    shows: list[ShowPnl]
    days: int
    total_km: float | None
    gross_income: float
    total_costs: float
    commissions: float
    net_profit: float
    profit_per_show: float
    insights: list[str]


class TourPlannerTool(Tool[TourInput, TourOutput]):
    name = "tour_planner"
    description = ("Budget a tour show by show: tickets and box office from capacity and "
                   "sell-through, artist fee under guarantee, door-split or versus deals, "
                   "merch profit, travel distance between cities, crew and production costs, "
                   "agent and manager commissions, per-show profit and break-even "
                   "sell-through.")
    input_model = TourInput
    output_model = TourOutput
    category = "music"

    async def run(self, args: TourInput, ctx: ToolContext) -> TourOutput:
        return plan_tour(args)


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(h))) * 1.25  # road factor


def plan_tour(a: TourInput) -> TourOutput:
    shows = sorted(a.shows, key=lambda s: s.date)
    days = (shows[-1].date - shows[0].date).days + 1
    daily = a.crew_size * a.daily_cost_per_person + a.vehicle_cost_per_day
    out: list[ShowPnl] = []
    prev: tuple[float, float] | None = None
    have_coords = all(s.lat is not None and s.lon is not None for s in shows)
    total_km = 0.0
    gross_total = costs_total = comm_total = 0.0
    gap_days = [1] + [max(1, (shows[i].date - shows[i - 1].date).days)
                      for i in range(1, len(shows))]

    def fee_for(s: Show, tickets: float) -> tuple[float, str]:
        box = tickets * s.ticket_price
        split = max(0.0, box - s.venue_costs) * s.door_split_pct / 100
        if s.deal == "guarantee":
            return s.guarantee, "guarantee"
        if s.deal == "door_split":
            return split, "door split"
        return (split, "versus: split") if split > s.guarantee else (s.guarantee,
                                                                     "versus: guarantee")

    for s, gap in zip(shows, gap_days, strict=True):
        tickets = round(s.capacity * s.expected_sell_through_pct / 100)
        box = tickets * s.ticket_price
        fee, used = fee_for(s, tickets)
        merch = tickets * a.merch_spend_per_head * a.merch_margin_pct / 100
        km = None
        if have_coords:
            here = (float(s.lat), float(s.lon))  # type: ignore[arg-type]
            km = _km(prev, here) if prev else 0.0
            prev = here
            total_km += km
        cost = daily * gap + a.production_cost_per_show + (km or 0) * a.cost_per_km
        comm = fee * (a.agent_commission_pct + a.manager_commission_pct) / 100
        profit = fee + merch - cost - comm
        # Break-even: lowest sell-through where show profit >= 0 (search in 1 % steps).
        be = None
        for pct in range(0, 101):
            t = s.capacity * pct / 100
            f, _ = fee_for(s, t)
            p = (f + t * a.merch_spend_per_head * a.merch_margin_pct / 100 - cost
                 - f * (a.agent_commission_pct + a.manager_commission_pct) / 100)
            if p >= 0:
                be = float(pct)
                break
        out.append(ShowPnl(city=s.city, date=s.date, tickets=tickets, box_office=_r(box),
                           artist_fee=_r(fee), deal_used=used, merch_profit=_r(merch),
                           travel_km=_r(km, 0) if km is not None else None, costs=_r(cost),
                           profit=_r(profit), break_even_sell_through_pct=be))
        gross_total += fee + merch
        costs_total += cost
        comm_total += comm
    net = gross_total - costs_total - comm_total
    losers = [o for o in out if o.profit < 0]
    tips = [f"{len(out)} shows over {days} days: net {net:,.0f} ({net / len(out):,.0f} per "
            "show) after costs and commissions."]
    if losers:
        tips.append(f"{len(losers)} show(s) lose money: " + ", ".join(
            f"{o.city} ({o.profit:,.0f})" for o in losers[:4])
            + ". Ask for a higher guarantee, cut a travel day or add a nearby support slot.")
    risky = [o for o in out if o.break_even_sell_through_pct is None
             or o.break_even_sell_through_pct > 85]
    if risky:
        tips.append("Break-even above 85% sell-through (or never): " + ", ".join(
            o.city for o in risky[:4]) + ".")
    long_drives = [o for o in out if o.travel_km and o.travel_km > 600]
    if long_drives:
        tips.append("Drives over 600 km before " + ", ".join(o.city for o in long_drives[:4])
                    + ": book a day off or fly.")
    merch_share = sum(o.merch_profit for o in out) / gross_total * 100 if gross_total else 0
    tips.append(f"Merch is {merch_share:.0f}% of income: a VIP bundle or limited item lifts "
                "spend per head.")
    return TourOutput(shows=out, days=days, total_km=_r(total_km, 0) if have_coords else None,
                      gross_income=_r(gross_total), total_costs=_r(costs_total),
                      commissions=_r(comm_total), net_profit=_r(net),
                      profit_per_show=_r(net / len(out)), insights=tips)


# ============================================================================ sync licensing
MEDIA_BASE: dict[str, tuple[float, float]] = {  # USD per side (master or publishing)
    "advertising_national": (25_000, 150_000),
    "advertising_regional": (7_500, 40_000),
    "advertising_online": (5_000, 35_000),
    "film_studio": (15_000, 80_000),
    "film_indie": (1_000, 12_000),
    "trailer": (25_000, 120_000),
    "tv_network": (3_000, 25_000),
    "tv_streaming": (5_000, 40_000),
    "video_game": (5_000, 40_000),
    "corporate": (2_000, 12_000),
    "social_influencer": (500, 5_000),
    "podcast": (250, 2_500),
}
USE_MULT = {"background": 0.6, "featured": 1.0, "theme": 1.7, "end_credits": 0.8,
            "lip_sync_performance": 1.3}
TERRITORY_MULT = {"local": 0.5, "national": 1.0, "regional": 1.4, "worldwide": 2.0}
TIER_MULT = {"emerging": 0.4, "established": 1.0, "hit": 2.5, "iconic": 5.0}


class SyncInput(ToolInput):
    media: Literal["advertising_national", "advertising_regional", "advertising_online",
                   "film_studio", "film_indie", "trailer", "tv_network", "tv_streaming",
                   "video_game", "corporate", "social_influencer", "podcast"] = Field(
        description="Where the music will be used.")
    use: Literal["background", "featured", "theme", "end_credits", "lip_sync_performance"] = (
        Field(default="featured", description="How prominent the music is."))
    duration_s: float = Field(ge=1, le=3600, description="Seconds of music used.")
    term_months: int | None = Field(default=12, ge=1, le=1200,
                                    description="License term in months; null = perpetuity.")
    territory: Literal["local", "national", "regional", "worldwide"] = Field(
        default="national", description="Where the production is shown.")
    track_tier: Literal["emerging", "established", "hit", "iconic"] = Field(
        default="established", description="How well known the song is.")
    exclusivity: bool = Field(default=False, description="Exclusive in the product category.")
    cutdowns: int = Field(default=0, ge=0, le=10,
                          description="Extra edits/cutdowns (e.g. 15s + 6s versions).")
    own_both_sides: bool = Field(default=True,
                                 description="You control both master and publishing (one-"
                                             "stop); otherwise quote one side.")


class SyncOutput(ToolOutput):
    per_side_low: float
    per_side_mid: float
    per_side_high: float
    total_low: float
    total_mid: float
    total_high: float
    multipliers: dict[str, float]
    renewal_option_fee: float
    checklist: list[str]
    insights: list[str]


class SyncLicenseQuoteTool(Tool[SyncInput, SyncOutput]):
    name = "sync_license_quote"
    description = ("Quote a sync (synchronisation) licence for using a song in ads, film, TV, "
                   "trailers, games or social content: an indicative low/mid/high fee per "
                   "side (master and publishing) from media, use, duration, term, territory, "
                   "song tier, exclusivity and cutdowns, with MFN logic, a renewal option "
                   "price and a clearance checklist.")
    input_model = SyncInput
    output_model = SyncOutput
    category = "music"

    async def run(self, args: SyncInput, ctx: ToolContext) -> SyncOutput:
        return quote_sync(args)


def quote_sync(a: SyncInput) -> SyncOutput:
    lo, hi = MEDIA_BASE[a.media]
    d = a.duration_s
    dur = 0.7 if d < 15 else 0.85 if d < 30 else 1.0 if d <= 60 else 1.2 if d <= 120 else 1.4
    t = a.term_months
    term = 2.2 if t is None else 0.6 if t <= 3 else 1.0 if t <= 12 else 1.5 if t <= 36 else 1.9
    mult = {"use": USE_MULT[a.use], "duration": dur, "term": term,
            "territory": TERRITORY_MULT[a.territory], "tier": TIER_MULT[a.track_tier],
            "exclusivity": 1.5 if a.exclusivity else 1.0,
            "cutdowns": 1 + 0.1 * min(a.cutdowns, 5)}
    m = math.prod(mult.values())
    low, high = lo * m, hi * m
    mid = math.sqrt(low * high)
    sides = 2 if a.own_both_sides else 1
    checklist = [
        "Confirm who controls the master (label/artist) and every publisher on the split "
        "sheet; all must approve.",
        "Agree MFN (most favoured nation): master and publishing get equal fees.",
        "Define media, term start date, territory, exclusivity category and cutdowns in "
        "writing.",
        "Approve the edit and context (no association with sensitive subjects without "
        "consent).",
        "Get a cue sheet from the producer so performance royalties flow from broadcasts.",
    ]
    if a.media.startswith("advertising") or a.media == "trailer":
        checklist.append("Ads and trailers: check any re-record or sound-alike clauses.")
    tips = [f"Indicative {low:,.0f}-{high:,.0f} per side (mid {mid:,.0f}); "
            f"{'both sides' if sides == 2 else 'one side'} {low * sides:,.0f}-"
            f"{high * sides:,.0f}."]
    if a.track_tier in ("hit", "iconic"):
        tips.append("Hit songs carry approval risk: artists can refuse; budget time for "
                    "approvals and have an alternative.")
    if t is None:
        tips.append("Perpetuity roughly doubles the fee; a 1-3 year term with a renewal "
                    "option is cheaper up front.")
    if a.media in ("social_influencer", "podcast") and a.track_tier != "emerging":
        tips.append("For small budgets, production music libraries cost far less than a "
                    "commercial release.")
    return SyncOutput(per_side_low=_r(low, 0), per_side_mid=_r(mid, 0),
                      per_side_high=_r(high, 0), total_low=_r(low * sides, 0),
                      total_mid=_r(mid * sides, 0), total_high=_r(high * sides, 0),
                      multipliers={k: _r(v, 2) for k, v in mult.items()},
                      renewal_option_fee=_r(mid * sides * 1.15, 0), checklist=checklist,
                      insights=tips)
