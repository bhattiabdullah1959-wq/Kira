# What to fix, and why KIRA should exist

Sample: **110 reviews from 4 sources** — 70 star-rated, dates 2022-12-20 to
2026-11-24. Sources: Apple App Store (70, official customer-reviews feed),
Hacker News (12 comments retained from 28 read, official Algolia API), Google
Play (20, read in the browser), ConsumerAffairs (8, read in the browser). The
full sheet is `replica/reviews.csv`; the ranked output is
`replica/feedback.md`; themes are in `replica/themes.json`.

This sample is deliberately skewed low: the App Store feed was sampled mostly
from 1–2 star reviews (plus 16 four/five-star rows so the sample is not only
anger), and the Play/ConsumerAffairs rows are recent complaints. The store
averages are 4.5/5 (App Store) and 4.1/5 (Play) across millions of ratings; this
is a study of the unhappy tail, not a claim that most users are unhappy.

**Collection limits, stated plainly.**
- **Reddit was unreachable.** Both `reddit.com/…/comments/….json` and
  `old.reddit.com` returned 403 / "blocked due to a network policy" without an
  account, and the official API needs OAuth credentials this build does not
  have. No Reddit quotes are used. Search snippets were not copied, because a
  snippet is not the review.
- Google Play does not expose a per-review rating in the page DOM, so those
  rows are unrated (the ranker weights them 0.6). The listing is linked.
- Apple's feed has no per-review permalink, so every App Store row links to the
  app's review page. The review text and date are exact.
- Hacker News comments are opinions in discussion threads, not product reviews;
  they are weighted as unrated and marked `hacker-news`. **Sixteen of the 28
  read were dropped as off-topic**: cinema-camera Alexa, Amazon Astro and other
  robots, Fire tablet strategy, Apple/Siri-only comparisons, Thread/Matter
  plumbing, Amazon retail search, a root how-to link, and personal anecdotes
  with no assistant feedback. They are kept with a reason each in
  `replica/reviews-dropped.csv`, not deleted.
- Reviews older than 18 months count half in the ranking (`--months 18`).

**Theme precision.** The control theme counts a review only when a
routine/group/light/timer/alarm/volume/thermostat word appears within 90
characters of a failure word in the same sentence ("broke", "stopped",
"inconsistent", "no longer", "won't work", ...). The first pass matched any
mention of "device" or "light", so privacy complaints and positive mentions
("Same as any other device", "My morning routine worked for years") counted as
control failures and inflated the theme to 62. The honest count is **12 reviews
from 3 sources**; setup and app dependency is the largest theme at 43/4.

## 1. What they hate

Ranked by the tool's weighted score. Counts are reviews matching the theme, not
unique people.

| # | theme | reviews | sources | what it means |
| --- | --- | --- | --- | --- |
| 1 | Setup, menus and app dependency | 43 (39%) | 4 | the phone app is mandatory, slow and changes under people |
| 2 | Replacing, unplugging or cancelling | 16 (15%) | 4 | people leaving, not just complaining |
| 3 | Music, audiobooks and playback | 20 (18%) | 4 | playback stops, speakers lose sync, libraries disappear |
| 4 | Breaks, drops or goes offline | 18 (16%) | 3 | unresponsive devices, connectivity, freezes |
| 5 | Routines, lights and timers fail | 12 (11%) | 3 | lights, groups, timers and routines stop working or forget their setup |
| 6 | Privacy, microphones and trust | 13 (12%) | 4 | always-listening, unprompted speech, "creepy" |
| 7 | Subscriptions and upgrade pressure | 12 (11%) | 4 | Alexa+ trials and "dumbed down" devices |
| 8 | Wrong, made-up or unhelpful answers | 9 (8%) | 3 | confident wrong answers, no source |
| 9 | Ads, sales pitches and "by the way" | 9 (8%) | 4 | ads on screens, upsell after answers |
| 10 | Mishears, ignores or does not understand | 7 (6%) | 3 | voices, accents, wake word |
| 11 | Too talkative and over-eager | 5 (5%) | 3 | personalities, follow-ups, suggestions |

**Control and routines fail** — 12 reviews, 3 sources. Fifth by weighted score,
but still the core daily job.
> "Had lights set up under different groups and worked great for awhile. These
> groups totally disappeared and Alexa assures me it didn’t delete anything."
> — App Store, 1★, 2026-11-22, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "routines are inconsistent, sometimes work, sometimes get it wrong, sometimes
> don't run at all"
> — Google Play, 2024-12-26, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

> "The new AI powered Alexa beta basically can't do egg timer, music, or light
> switch duties as reliably as the old Alexa, which basically makes it useless."
> — Hacker News, 2026-10-27, https://news.ycombinator.com/item?id=50264815

**Setup and app dependency** — 43 reviews, 4 sources.
> "I am forced to use this app with Echo devices."
> — Google Play, 2026-06-26, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

> "Configuring it to different Wifi is difficult - to an extent that it will take
> hours just to start the setup on ALEXA."
> — ConsumerAffairs, 2024-07-15, https://www.consumeraffairs.com/home_electronics/amazon-echo.html

**Music, audiobooks and playback** — 20 reviews, 4 sources.
> "I can’t pause what I’m listening to. It just tells me there is nothing to
> resume when it is currently playing."
> — App Store, 2★, 2026-11-22, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "she ALWAYS says, “I have no data to provide a reason why the music stopped.”"
> — App Store, 1★, 2026-11-21, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

**Breaks, drops or goes offline** — 18 reviews, 3 sources.
> "My Echo stopped working and Alexa doesn’t help."
> — App Store, 1★, 2026-11-19, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "Once I’m away from my home WiFi it just gets slow, unresponsive, and
> frustrating to use."
> — App Store, 3★, 2026-11-19, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

**Replacing, unplugging or cancelling** — 16 reviews, 4 sources.
> "I can't wait to throw this stupid thing in the e-waste pile."
> — Google Play, 2025-10-03, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

**Privacy, microphones and trust** — 13 reviews, 4 sources.
> "It is really creepy and many times I just unplug the device"
> — App Store, 1★, 2026-11-18, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "The devices are now intruding on conversations and phone calls without the
> \"wake word.\""
> — Google Play, 2026-08-11, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

**Subscriptions and upgrade pressure** — 12 reviews, 4 sources.
> "I woke up this morning to find out that Alexa automatically “enrolled” me in
> a three-month trial of Alexa+ without me ever giving my device permission to
> do so."
> — App Store, 1★, 2026-11-21, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "I need Kindle Assisted reading so can't use Alexa+, and the devices have been
> intentionally \"dumbed down\" to persuade me to upgrade."
> — Google Play, 2026-08-11, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

**Wrong or made-up answers** — 9 reviews, 3 sources.
> "She then repeats the right answer. She’s useless."
> — App Store, 1★, 2026-11-22, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

> "Alexa is misleading and constantly making excuses for its “mistakes” when it
> comes to fact based questions"
> — App Store, 2★, 2026-11-15, https://apps.apple.com/us/app/amazon-alexa/id944011620?see-all=reviews

**Ads and "by the way"** — 9 reviews, 4 sources.
> "The Echo Show shows commercials like every 4th photo."
> — ConsumerAffairs, 2025-06-21, https://www.consumeraffairs.com/home_electronics/amazon-echo.html

> "And everything was great until some moron jack** at Amazon decided to add all
> this \"By the way\" statements after every question and it's really really
> pissing me off."
> — ConsumerAffairs, 2023-03-13, https://www.consumeraffairs.com/home_electronics/amazon-echo.html

> "I am so sick of Alexa and her stupid suggestions that you cannot shut off."
> — ConsumerAffairs, 2023-02-26, https://www.consumeraffairs.com/home_electronics/amazon-echo.html

**Mishears or ignores you** — 7 reviews, 3 sources.
> "it takes several tries for it to recognize her voice EVERY. SINGLE. TIME."
> — Google Play, 2025-10-03, https://play.google.com/store/apps/details?id=com.amazon.dee.app&showAllReviews=true

**Too talkative** — 5 reviews, 3 sources. **Small n**: direction, not trend.
> "It’s intrusive and unnecessary and it makes me feel like I’m under a
> microscope in my own home."
> — ConsumerAffairs, 2023-02-26, https://www.consumeraffairs.com/home_electronics/amazon-echo.html

## 2. What is missing, asked for by name

The theme table has no `request` rows because these are mostly restore-requests,
not new-feature wishes. Thirteen rows matched the request patterns; the full list
is in `feedback.md`. The concrete asks:

| ask | evidence |
| --- | --- |
| A way to turn off suggestions and "by the way" chatter | "Amazon, give your customers the ability to shut off your stupid stupid suggestions!" (ConsumerAffairs, 2023-02-26) |
| A timer that reliably makes a sound | "There is no way to get it to play a sound anymore." (Google Play, 2025-04-26) — "no way to" is literal, not rhetorical |
| Shopping lists with per-item store and a sane layout | "I can't even add which store I want to buy an item." (Google Play, 2025-03-21); "Do you still think every store in America has the same layout and we don't need to be able to customize that?" (Google Play, 2026-07-14) |
| Groups and speaker pairings that survive updates | "Groups and speaker pairings are broken and need to be setup again." (App Store, 2★, 2026-11-23) |
| Third-party list access instead of app lock-in | "If you're going to force us to use this app for our shopping list by making it difficult to use 3rd party apps" (Google Play, 2025-03-21) |
| Settings access when the internet is down | "it's hard to manage the various devices and find settings for all when the internet does go down." (Google Play, 2025-01-13) |
| A local, privacy-first option | "I guess I will just buy an old Alexa and hack it." (Hacker News, 2026-10-13, https://news.ycombinator.com/item?id=50074074) |
| A voice that adapts to how the household actually uses it | "I wish it was smarter to adapt to how the devices are used" (App Store, 3★, 2026-11-19) |

## 3. What is unsolved (the positioning gap)

These are whole jobs the original does not do for this sample, not missing
buttons.

1. **A voice assistant that behaves like an appliance, not a service.** No
   account, no subscription, no ads, no redesign that moves the buttons. Evidence:
   subscription 12/4, ads 9/4, setup 43/4, churn 16/4.
2. **Privacy a normal household can operate.** Local processing, a visible
   microphone state, a transcript you can read and clear, and a hard switch that
   stops outbound traffic. Evidence: privacy 13/4, ads 9/4.
3. **Boring reliability for the jobs people actually use.** Lights, timers,
   lists and music, for every voice in the house, without a model upgrade making
   them worse. Evidence: control 12/3, reliability 18/3, mishearing 7/3.
4. **Working when the internet is not.** Local control and honest degradation
   instead of "unresponsive" and a forced app. Evidence: reliability 18/3,
   offline quotes in `reviews.csv`.
5. **Commands that stay put.** Same room names, same aliases, no cloud-side
   rename or reorganisation. Evidence: control 12/3, churn 16/4.

## 4. Fix plan

Ranked by evidence × how cheaply this codebase can close the gap. Sizes: S is a
day, M is a few days, L is a week or more. Each item gets a row in
`features.csv` with `original=no`; none of them changes the parity score.

| # | change | size | skill | evidence | feature row |
| --- | --- | --- | --- | --- | --- |
| 1 | **No-ads guarantee, enforced.** Keep the persona rule, and add a reply-lint test that fails on promo/follow-up phrases ("by the way", "would you like", "on sale", "try", "upgrade"). | S | build + backend tests | ads 9/4, chattiness 5/3 | No ads, sponsorships or upsell in any spoken answer |
| 2 | **No account, no subscription, said out loud.** README, install scripts and the panel state that core jobs need neither; a test asserts the bridge boots with no cloud credentials. | S | brand + build | subscription 12/4, setup 43/4 | No account or subscription for any core feature |
| 3 | **Brevity by construction.** Lower the spoken cap in `SOUL.md` to two sentences and one optional clarification, and test that an answer never appends an unprompted offer. | S | build | chattiness 5/3, ads 9/4 | (covered by #1's row) |
| 4 | **Internet-off switch on the HUD.** `PUT /api/net/offline` exists; add the visible toggle, its state and a test that it wins over a live probe. | S | build | reliability 18/3, privacy 13/4 | Manual internet-off switch on the HUD |
| 5 | **Per-room microphone mute and listening state on the wall panel.** Expose the existing per-room mute booleans and satellite state as buttons, with the same confirmation the voice path uses. **Delivered as announcements-only; hardware mic kill not implemented.** | M | build + backend | privacy 13/4 | Per-room announcement mute and listening state on the wall panel |
| 6 | **One-tap clear of the local transcript.** `DELETE /api/transcript` plus a panel action and a test that the rows are gone from SQLite, not just the DOM. | M | backend + build | privacy 13/4 | One-tap clear of the local transcript |
| 7 | **Stable aliases, documented.** A `config/aliases.yaml` with room and device names, loaded by the bridge and documented as the one place to rename; a test that an unknown alias asks instead of guessing. | M | build | control 12/3, churn 16/4 | Stable room and device aliases that do not change under the household |

### Progress

- [x] **#1 No-ads reply lint.** `bridge/kira_bridge/reply_lint.py` drops the
  sentence that carries an ad, upsell or filler offer from Home Assistant, web
  and model answers before anything is spoken. The persona states the rule.
  Tests: `tests/test_reply_lint.py` (14) and five router cases.
- [x] **#2 No account, no subscription.** README, the System panel guarantee
  line (`No account · no subscription · no ads`) and `tests/test_api.py` now
  assert that no account/billing configuration exists. Browser case `L-H11`
  checks the visible line.
- [x] **#3 Brevity by construction.** `limit_sentences()` keeps two statements
  plus one clarifying question; it runs after the ad lint on HA, web and model
  answers. `SOUL.md` says the same. Tests: 3 sentence-cap cases and a router
  case.
- [x] **#4 Internet-off switch.** A real track-and-thumb switch (not a chip)
  with `role="switch"`, `aria-checked`, a measured-state line and a toast. It
  calls `PUT /api/net/offline` and publishes `kira/net`. API test plus `L-H8`
  and `L-H12`; round-trip verified in the cloud browser at 1440 and 432 css px,
  no horizontal overflow.
- [x] **#5 Room announcement mute and listening state.** The control is named
  honestly: Mute/Resume announcements, state `announcements off`, a visible note that
  listening stays on, and HA-friendly names that say announcements. It exposes
  the existing `input_boolean.kira_dnd_*` booleans. `L-H9` checks the copy and
  round-trip. A hardware microphone kill is still out of scope and remains
  partial in the separate "Mic mute switch" row.
- [x] **#6 Clear transcript.** `DELETE /api/transcript` deletes the SQLite rows;
  the panel has a one-tap Clear button; `LiveBackend` and `MockBackend` both
  clear their local copy. API test plus `L-H10`.
- [x] **#7 Stable aliases.** `config/aliases.yaml` is loaded by the bridge and
  expanded before Home Assistant sees the text. The router answers "which room is
  X" locally and asks with `AliasBook.question()` when X is unknown. A name
  listed for two different targets is ambiguous: it resolves to no target, is
  left unexpanded, and asks which one. Other unknown names go to HA's area
  registry. Tests: 9 alias cases and 8 router cases. The file is mounted
  read-only in compose.

Deliberately **not** in this plan:

- A phone app. Complaint #2 is app dependency; the answer is the wall panel and
  voice, not another app.
- A better wake word or microphone array. Real, but hardware work with no
  software fix in this repo (`test-plan.md` lists it as unverified).
- Any comparison page or ad that names the original. That is a legal question
  for a lawyer, and the brand rule is no borrowed name in the product.
- Buying music, calling 911, or face recognition. Out of scope for the same
  reasons as `recon.md`.

## 5. The angle

Three options, each grounded in a theme above. The recommended one drives
`replica-brand` and (if it ever exists) a landing page.

**A — the appliance, not the service (recommended).**
> For Home Assistant households whose voice assistant keeps changing, selling
> and breaking, KIRA is a local voice layer that keeps the same commands: no
> account, no ads, no subscription, and the house still works when the internet
> is off.
> Evidence: setup 43/4, churn 16/4, subscription 12/4, control 12/3, ads 9/4,
> reliability 18/3.

Why this one: it is structural, not a promise. The bridge, the panel and the HA
intents are already local; no account or billing code exists to remove; the
internet gate is measured. It also matches the audience that can actually run
this repo — people with Home Assistant and a spare box — instead of pretending
it is a mass-market Echo replacement.

**B — privacy you can operate.**
> For people who unplugged their speaker because it felt creepy, KIRA runs on
> your own box, shows what it heard, and has a hard switch that stops it going
> online.
> Evidence: privacy 13/4, ads 9/4.

Strong and true, but "privacy" is crowded positioning and the visible transcript
and clear button do not exist yet (fixes #4–#6). It becomes the sharper angle
after those land.

**C — one sentence, no sales pitch.**
> For households tired of "by the way" ads and upgrade pitches, KIRA answers in
> one sentence and never sells anything.
> Evidence: ads 9/4, chattiness 5/3 (small sample).

Cheapest to prove and very concrete, but it leads with a negative and undersells
the house control that is the actual daily job. Use it as a supporting line, not
the headline.

## 6. Claims to avoid

- "Works flawlessly" or "never breaks": setup/app dependency (43/4) and
  reliability (18/3) are the biggest themes, the control failures still number
  12/3, and this build has not run on the real hardware yet.
- Anything with the original's name in the product name, app name, store listing
  or ad. A factual comparison page is a legal question for a lawyer.
- Reviewer quotes as testimonials. They are research; the FTC's 2024 rule and
  the skill's own rule forbid dressing them up as endorsements of KIRA.
- "Fully private" while the optional web layer exists. The honest claim is local
  by default, with a measured gate and an explicit offline switch.
- 911 calling, voice ID, or face recognition. None of it is built, and the
  original's gap there (one ConsumerAffairs review bought it for 911) is not
  KIRA's to claim.
