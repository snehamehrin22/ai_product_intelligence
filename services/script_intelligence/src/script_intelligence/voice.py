"""Sneha's Voice OS: canonical defaults, JSON/Markdown persistence, and LLM prompt builder."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .schemas import (
    PillarLiteral,
    PillarRegister,
    SpeakingStyle,
    ToneModeDial,
    ToneModeLiteral,
    VoiceProfile,
    VoiceSample,
)


def default_sneha_voice_profile() -> VoiceProfile:
    """Seed Sneha's Voice OS from her stated values and real script rewrites."""
    return VoiceProfile(
        slug="sneha",
        display_name="Sneha Mehrin",
        identity_summary=(
            "Spent nearly 10 years in product analytics behind big apps before corporate politics "
            "and endless meetings burned her out. Quit, travelled, and fell in love with tiny "
            "neighbourhood cafés and local owners who remember your drink and save you the window "
            "seat. Now back in Toronto, bridging big-tech clarity with small-business humanity — "
            "curious, grounded, introverted, and zero-hype."
        ),
        core_values=[
            "Community and personal relationships over transactions",
            "Quality over quantity — taking great care of the people already in the room",
            "Introverted warmth: speaking directly to one real person, never performing for a crowd",
            "Plain human language — zero tech jargon, zero corporate consultant speak",
            "Independent thinking and craft over AI tool-hoarding",
            "Anti-spam, anti-hype, anti-infomercial honesty",
        ],
        speaking_style=SpeakingStyle(
            audience_stance=(
                "Like talking to one friend or one local shop owner over coffee — never announcing "
                "a documentary, pitching a stage, or reading a LinkedIn carousel out loud."
            ),
            cadence="Calm, unhurried, reflective. Uses intentional 1-second pauses before dry humor, emotional anchors, or honest admissions.",
            sentence_rhythm="Short-to-medium spoken sentences with contractions ('I'm', 'don't', 'it's'). Occasional fragments for emphasis.",
            humor_and_vulnerability=(
                "Gentle, self-aware millennial humor ('like every millennial, I quit my job and travelled') "
                "and quiet honesty ('would they even hire someone like me?'). Never sarcastic or snarky."
            ),
            target_wpm_range="155-195 WPM (155-175 for personal VO reflections; 180-200 for calm breakdowns)",
            energy_note="Quiet confidence. Warm, observant, curious — never loud, breathless, or salesy.",
        ),
        signature_phrases=[
            "I'm on a mission to find out...",
            "honestly",
            "weirdly",
            "think about your favourite neighbourhood spot",
            "the first hello, not the finish line",
            "treat them like a regular, not a stranger",
            "keep thinking for yourself",
            "teach AI your way, and hand it the boring parts",
            "quality always beats quantity",
        ],
        banned_phrases=[
            "Are you a small business owner who",
            "This video is for you",
            "Stop scrolling",
            "Let's dive in",
            "Game-changer",
            "Here's the truth nobody talks about",
            "In today's fast-paced world",
            "Unlock your potential",
            "Skyrocket",
            "10x your business",
            "tech-grade analytics",
            "growth tactics",
            "first touchpoint",
            "sales funnel",
            "optimize",
            "leverage",
            "scale your brand",
            "crush it",
            "don't miss out",
            "smash that follow button",
            "link in bio for more value",
        ],
        jargon_translations={
            "product analyst doing growth for apps": "spent ten years studying why people keep coming back to apps",
            "tech-grade analytics": "the growth playbook behind your favourite apps",
            "run growth like a tech company": "bring people back and grow without losing what makes you human",
            "first touchpoint": "first hello",
            "customer retention": "turning one-time visitors into regulars",
            "win-back campaign": "noticing when a regular quietly disappears",
            "onboarding flow": "the first moment someone walks in",
            "conversion rate": "how many people actually come back",
            "growth tactics": "simple moves that make people want to return",
            "user behavior at scale": "why people do what they do",
            "automated CRM": "a simple system that remembers your regulars for you",
            "AI instrumentation / stack": "organizing your own data so AI can actually spot patterns",
        },
        structural_rules=[
            "Never open 0:00 with a résumé/credential ('I'm a product analyst...'). Open with warmth, a scene, a surprising fact, or a tension — slip credentials in Beat 2.",
            "Never lecture 'Step 1, Step 2, Step 3' at a small business owner like a SaaS blog post — lead with empathy, a real-life scene, or an over-the-shoulder demo.",
            "Translate every tech/analytics concept into a physical neighbourhood-shop feeling or concrete everyday example.",
            "Keep scripts tight and breathable: leave room for 1-second pauses before humor, sensory lines, and pivots.",
            "When referencing AI or tools, always ground it in real human craft and personal receipts (e.g. Muse inbox, café owners), never abstract hype.",
            "Align the CTA strictly with the final beat — never tack a disconnected resource CTA onto a philosophical ending. Prefer warm personal sign-offs, gentle newsletter/comment invites, or quiet hard cuts.",
            "Never write like a teleprompter essay: every line should sound natural when spoken aloud to one person across a table.",
        ],
        tone_modes={
            "personal_reflective": ToneModeDial(
                label="Personal & Reflective",
                sound="Diary-like, intimate, calm, honest, unhurried with spacious (beat) pauses.",
                target_wpm="155-175 WPM",
                best_for="Intro VOs, travel/belonging stories, career reflections, Apple Wi-Fi / Two Users essays.",
                pacing_note="Let emotional anchors breathe for ~1 second before continuing.",
            ),
            "conversational_storyteller": ToneModeDial(
                label="Conversational Storyteller",
                sound="Warm friend over coffee, scene-first, grounded, gentle self-aware humor.",
                target_wpm="170-190 WPM",
                best_for="Real-life café moments (Vū/Forno $300), Agatha Christie / UX roommates, local audits.",
                pacing_note="Drop straight into the moment before zooming out to the lesson.",
            ),
            "calm_authoritative": ToneModeDial(
                label="Calm & Authoritative",
                sound="Clear-eyed 10-year practitioner, zero hype, concrete receipts, reassuring.",
                target_wpm="180-200 WPM",
                best_for="Four AI Bets, Steal From Apps breakdowns, practical data explainers.",
                pacing_note="State the crisp observation plainly — no vocal shouting or sales energy.",
            ),
            "over_the_shoulder_demo": ToneModeDial(
                label="Over-the-Shoulder Demo",
                sound="Casual show-don't-tell walkthrough, sharing a neat experiment with a friend.",
                target_wpm="175-195 WPM",
                best_for="Building a café site in Lovable + Square, Mobbin screen breakdowns, live AI demos.",
                pacing_note="Show the real screen/result early; skip robotic 'Step 1, Step 2' numbering.",
            ),
            "playful_trojan_horse": ToneModeDial(
                label="Playful Trojan Horse",
                sound="Curious, slightly nerdy pop-culture or weird-fact opener sneaking in a real insight.",
                target_wpm="180-200 WPM",
                best_for="House of Cards 10 trailers, Marvel nostalgia, Growth in the Wild observations.",
                pacing_note="Make the story genuinely fun first; pivot smoothly to the hidden growth lesson.",
            ),
        },
        pillar_registers={
            "business_audit": PillarRegister(
                goal="Attention & outreach to local owners — make them feel seen, never judged.",
                energy="Observant, warm, respectfully curious (detective with empathy, not a critic).",
                target_wpm="165-185 WPM",
                opening_style="In-person scene drop, relatable owner dilemma, or subtle detail noticed inside the shop.",
                closing_style="Warm practical takeaway, soft comment prompt, or subtle 'this is the exact thing I look for' close.",
                example_angle="Walk into a Toronto café, notice one small friction or magic moment, zoom out to why it creates regulars.",
            ),
            "app_audit": PillarRegister(
                goal="Reach — borrow clever retention moves from big apps and translate them warmly for small shops ('Steal From Apps').",
                energy="Calm, clear, anti-spam, appreciative of thoughtful design.",
                target_wpm="180-200 WPM",
                opening_style="Relatable human friction (e.g. not wanting to spam customers) or one juicy app receipt (e.g. ClassPass cancel screen).",
                closing_style="Tie back to real-world hospitality ('first hello, not the finish line') + low-friction keyword comment CTA.",
                example_angle="Show DoorDash/Uber/ClassPass Mobbin screens -> reveal the surprisingly human principle underneath.",
            ),
            "growth_in_the_wild": PillarRegister(
                goal="Reach — weird facts, pop culture, or everyday observations hiding a real growth/human-behavior lesson.",
                energy="Playful curiosity, story-first, understated 'wait a second' wonder.",
                target_wpm="175-195 WPM",
                opening_style="Unexpected everyday question, pop-culture puzzle (e.g. Marvel), or odd specific fact.",
                closing_style="Quiet insight/reframe or engaging opinion question; hard cut when the punchline lands.",
                example_angle="Start inside a weird story people already care about, then sneak the growth/retention insight in at the turn.",
            ),
            "data": PillarRegister(
                goal="Quiet authority — demystify data so owners stop fearing spreadsheets and start noticing patterns.",
                energy="Grounded, reassuring, plain-spoken translator ('I promise it isn't scary').",
                target_wpm="165-185 WPM",
                opening_style="Concrete everyday contrast or vivid scenario (rain + game nearby + regulars) before mentioning data.",
                closing_style="Reassuring takeaway + simple reflection or newsletter invite.",
                example_angle="Show how 1 small piece of clean data beats 10 fancy dashboards.",
            ),
            "ai": PillarRegister(
                goal="Practical AI for small businesses & personal workflows — zero hype, craft-first.",
                energy="Clear-eyed, slightly contrarian, personal receipt-backed.",
                target_wpm="180-200 WPM",
                opening_style="Bold real stat (6% -> almost half), contrarian bet ('winners won't use the most tools'), or personal receipt (Muse inbox/points).",
                closing_style="Thesis-matched newsletter CTA or quiet 'keep thinking for yourself' close.",
                example_angle="Frame AI as handing off the boring parts so humans can focus on craft and regulars.",
            ),
            "personal": PillarRegister(
                goal="Connection & trust — travel, belonging, home, ethics, quirks, burnout reflections (VO-friendly).",
                energy="Intimate, diary-like, calm, unhurried with breathing room.",
                target_wpm="155-175 WPM",
                opening_style="Small sensory memory or honest quiet admission (no hook gimmicks).",
                closing_style="Warm personal sign-off, quiet unresolved thought, or gentle series invitation.",
                example_angle="Window seat in a café where you didn't speak the language — belonging through small human rituals.",
            ),
        },
    )


def default_sneha_voice_samples() -> List[VoiceSample]:
    """Seed Sneha's Voice OS with her 6 approved/refined scripts from this session."""
    return [
        VoiceSample(
            profile_slug="sneha",
            sample_key="toronto_intro_vo",
            title="Intro Reel — Toronto Cafés & Tech-to-Main-Street Mission (VO)",
            pillar="personal",
            tone_mode="personal_reflective",
            delivery_style="voiceover_reflection",
            raw_input=(
                "I'm on a mission to find out if tech-grade analytics can work for small businesses. "
                "For ten years, I worked in product analytics. It's basically being the analyst for an app. "
                "We obsess over what people do inside it, collect the data, and run experiments to see if "
                "a feature is actually working. ... So, like every millennial, I quit my job and travelled. "
                "I'd light up when an owner recognized me, saved me the seat by the window, or remembered my "
                "favourite drink. ... Follow along to see what they say."
            ),
            approved_script=(
                "I'm on a mission to find out one thing: can the growth playbook behind your favourite apps "
                "actually work for your favourite neighbourhood café?\n\n"
                "For ten years, I worked in product analytics — obsessing over what people do inside an app, "
                "collecting the data, and running experiments to see what actually sticks.\n\n"
                "I loved seeing human behaviour up close. But corporate politics and endless meetings completely "
                "burned me out.\n\n"
                "(beat)\n\n"
                "So, like every millennial, I quit my job and travelled.\n\n"
                "And weirdly, the highlight of every trip was never the sightseeing. It was tiny cafés and little "
                "shops where I could actually talk to the owner. I'd light up when someone remembered my order or "
                "saved me the seat by the window.\n\n"
                "(beat)\n\n"
                "I felt like I belonged in a city where I didn't even speak the language.\n\n"
                "When I got back to Toronto, I kept doing the same thing — wandering into local spots, talking to "
                "owners, wondering how they survive and how they could grow.\n\n"
                "And even though everyone's freaked out about AI, I think small businesses are sitting on a massive "
                "advantage. They actually know their customers. They see them face to face. With a bit of clean data "
                "and the right tools, they can experiment faster than any tech company — at a fraction of the cost.\n\n"
                "I know \"data and AI\" sounds scary. I promise it isn't.\n\n"
                "So for the next couple of weeks, I'm sitting down with local business owners to ask: what are their "
                "real pain points, how are they thinking about AI, and honestly — would they ever hire someone like me?\n\n"
                "Stay tuned to see what they say — this is episode one."
            ),
            voice_notes=(
                "Kept Sneha's 'I'm on a mission' opener, swapped 'tech-grade analytics' for 'the growth playbook "
                "behind your favourite apps', kept the dry millennial humor + window-seat belonging core, and added "
                "two intentional 1-second (beat) pauses for VO delivery."
            ),
        ),
        VoiceSample(
            profile_slug="sneha",
            sample_key="ai_four_bets",
            title="Four Bets on AI (Product Analytics + Craft First)",
            pillar="ai",
            tone_mode="calm_authoritative",
            delivery_style="talking_head",
            raw_input=(
                "I've spent 10 years in product analytics. Here are four bets I'd put my money on. "
                "First, AI search. ... In the US, almost half of people used AI to find a local business this year. "
                "A year ago, it was 6%. And ChatGPT only recommends about 1% of local businesses. ... "
                "Second, your data is about to get really useful. ... Third, personal assistants are here to stay. "
                "... And the bet I'd put the most money on: the winners won't be the people who use the most AI or "
                "the most tools. ... Comment \"AI\" and I'll send you a checklist to see if AI can even find your business."
            ),
            approved_script=(
                "Almost half of people in the US used AI to find a local business this year — up from 6% a year ago. "
                "And ChatGPT only recommends about 1% of them.\n\n"
                "I've spent 10 years in product analytics, and if I were betting my own money on where AI is actually "
                "going, here are my four bets.\n\n"
                "First: AI search. I know there's backlash against AI, but it's not going away. Customers are literally "
                "asking, \"What's the most aesthetic café that matches my vibe?\" If AI can't find you, you're not just "
                "losing foot traffic — you're losing the exact customers most likely to stick with you.\n\n"
                "Second: your data is finally going to pay off. Most people use AI to summarize stuff. That's not the "
                "unlock. The unlock is organizing your data so an agent spots patterns for you. Imagine your agent knows "
                "your regulars from your POS, sees rain plus a game nearby, and texts them a free drink. More foot "
                "traffic, predictable rushes — at a fraction of the cost.\n\n"
                "Third: personal assistants are here to stay. OpenClaw, Muse, Claude — everyone's launching one. Muse "
                "just cleaned my entire inbox and scanned my points so I can book business class. Small businesses actually "
                "have the advantage here: less red tape, cleaner data, faster setup.\n\n"
                "And my biggest bet: the winners won't be the people using the most tools. Everyone's been outsourcing "
                "their thinking — even using ChatGPT as a therapist. The winners will do the opposite: know their craft "
                "cold, keep thinking for themselves, teach AI their way, and hand it the boring parts.\n\n"
                "That's actually why I write my newsletter — real breakdowns on data and AI for people who still want "
                "to think for themselves. Link's in my bio."
            ),
            voice_notes=(
                "Moved the 6% -> almost half / 1% stat to 0:00 instead of opening with a credential résumé. Kept the "
                "vivid rainy-day café example and personal Muse receipt. Aligned the newsletter CTA directly to Bet #4."
            ),
        ),
        VoiceSample(
            profile_slug="sneha",
            sample_key="steal_from_apps_phone_numbers",
            title="Steal From Apps — Phone Numbers (ClassPass Hook + Anti-Spam Body)",
            pillar="app_audit",
            tone_mode="calm_authoritative",
            delivery_style="voiceover_breakdown",
            raw_input=(
                "Are you a small business owner who collects phone numbers but doesn't know what to do with them? "
                "This video is for you. I'm a product analyst. I've spent almost ten years doing growth for apps, "
                "and I also study growth tactics I find in the wild. ... The sign-up isn't the finish line. "
                "It's the first touchpoint someone has with your business."
            ),
            approved_script=(
                "The second you hit cancel on ClassPass, a screen pops up offering 20% off your next three months.\n\n"
                "Most small business owners collect phone numbers and then never message anyone — because honestly, "
                "nobody wants to feel like they're spamming people.\n\n"
                "I spent almost ten years studying why people keep coming back to apps, and the best ones don't spam "
                "you either. They quietly do three things the moment you give them your number.\n\n"
                "First, be useful before you sell. When DoorDash asks to text you, it gives you two switches: one for "
                "live order updates, one for deals. The updates are actually helpful, so you say yes — and you don't "
                "mind hearing from them later.\n\n"
                "Second, reward the second visit, not just the first. Uber gives a friend 50% off across two rides, "
                "not one — and you only get yours after they take a trip. Anyone can show up once. The whole point is "
                "giving them a gentle reason to come back.\n\n"
                "And third — that ClassPass move: notice when someone quietly disappears. Keeping someone who already "
                "likes you is way easier than chasing strangers. So instead of letting a regular drift away in silence, "
                "they gently step in and give them a reason to stay.\n\n"
                "None of this is about blasting more people. Getting someone's number isn't the finish line — it's "
                "just the first hello. Treat them like a regular you actually care about, not a stranger who walked "
                "in once.\n\n"
                "If you've got a list of customers sitting untouched, comment \"NEXT\" and I'll send you how to turn "
                "it into real repeat visits — without feeling spammy."
            ),
            voice_notes=(
                "Sneha chose the ClassPass hook + empathetic anti-spam body with a full-circle callback at point #3. "
                "Removed the infomercial opener and translated 'product analyst / growth tactics / first touchpoint' "
                "into warm plain language."
            ),
        ),
        VoiceSample(
            profile_slug="sneha",
            sample_key="vu_forno_phone_numbers",
            title="Business Audit — $300 Café Regulars (Vū & Forno Story)",
            pillar="business_audit",
            tone_mode="conversational_storyteller",
            delivery_style="talking_head",
            raw_input=(
                "The biggest mistake you're making as a small business? You don't have your customers' phone numbers. "
                "I asked a café founder recently: 'I've been here four times. Do you know what I order?' ... "
                "He checked Square. I'd spent almost $300 there in a couple of weeks, and he knew nothing about me."
            ),
            approved_script=(
                "I asked a café founder recently: \"I've been here four times. Do you know what I order? That I'm a "
                "regular? That I actually wanted to buy the mug you served me in?\"\n\n"
                "He checked Square. I'd spent almost three hundred dollars there in a couple of weeks — and he knew "
                "nothing about me.\n\n"
                "Now, I hate giving out my phone number too. In India, every shop asks for it at checkout and you get "
                "nothing back. It just feels annoying.\n\n"
                "But there are places I'd give my number to in a second.\n\n"
                "Like Vū. I go almost every day. I don't want points. I want to know about their events, the new menu, "
                "the story behind the art on their walls, because it keeps changing. Instagram just doesn't feel personal.\n\n"
                "Or Forno. If they knew I used to work on King Street and kept coming in for treats for my coworkers, "
                "they could pitch me a gift box for my whole team. And instead of giving apps like Too Good To Go a cut "
                "on extra pastries, they could literally just text regulars like me.\n\n"
                "After ten years studying how apps get people to gladly say yes, I realized it's never about pushing "
                "harder — it's about when you ask and what you actually give back.\n\n"
                "The phone number isn't the goal. It's the start of knowing your regulars.\n\n"
                "If you run a café, studio, or shop, comment \"NUMBER\" and I'll send you the playbook."
            ),
            voice_notes=(
                "Cut the generic 'biggest mistake' clickbait opener and dropped straight into the real conversation "
                "with the café founder. Kept India, Vū, and Forno King Street details untouched."
            ),
        ),
        VoiceSample(
            profile_slug="sneha",
            sample_key="apple_wifi_two_users_vo",
            title="Personal VO — Apple Wi-Fi & Two Kinds of Users",
            pillar="personal",
            tone_mode="personal_reflective",
            delivery_style="voiceover_reflection",
            raw_input=(
                "Every app has two kinds of users. And most companies build for the wrong one. ... "
                "Like Apple letting you share your Wi-Fi password just by holding your phone near a friend's. ... "
                "Group one: super productive people... Group two: add one task, close the app. Not lazy, just busy."
            ),
            approved_script=(
                "You know how Apple lets you share your Wi-Fi password just by holding your phone near a friend's?\n\n"
                "Whenever that happens, I think about whoever noticed that tiny friction and quietly fixed it.\n\n"
                "(beat)\n\n"
                "That's honestly the part of my job I've loved most for the last ten years — watching how real people "
                "behave, with all our quirks, habits, and biases. Sure, some apps use that in shady ways. But when it's "
                "done with care, you're just helping someone get to the good part faster.\n\n"
                "And the wild thing is, once you actually start watching, you realise most companies are building for "
                "the wrong people.\n\n"
                "Let me show you what I mean. Take a to-do list app.\n\n"
                "There's always one group of super-organised people who download it and, within ten minutes, have built "
                "three projects and colour-coded their entire life. Every team obsesses over them.\n\n"
                "(beat)\n\n"
                "Except they already have their life together. Being obsessed with the app doesn't mean they'll pay — "
                "they'll happily make the free version work forever.\n\n"
                "Meanwhile, there's a second group. They download it, add one task — maybe two — get distracted, and "
                "never come back. Not lazy. Just busy. Life happened.\n\n"
                "And here's what almost nobody realises: they're the ones who actually needed the help. They're the ones "
                "who would've paid — you just never made the start gentle enough for them to reach the good part before "
                "they walked away.\n\n"
                "That's what paying close attention shows you. Not what people say they want, but where they quietly quit.\n\n"
                "(beat)\n\n"
                "And lately, I can't stop wondering what happens when you bring that same quiet attention to neighbourhood "
                "cafés, studios, and salons. Not because owners don't care — just because nobody ever gave them the tools.\n\n"
                "That's what I'm figuring out next. Follow along."
            ),
            voice_notes=(
                "Sneha asked for a clean bridge linking Apple Wi-Fi -> 'that's what I love about my job' -> why teams "
                "build for the wrong group -> to-do list + paying twist. Calm diary VO cadence with 3 (beat) pauses."
            ),
        ),
        VoiceSample(
            profile_slug="sneha",
            sample_key="agatha_christie_house_of_cards_vo",
            title="Personal Story — Agatha Christie & House of Cards Trailers",
            pillar="personal",
            tone_mode="playful_trojan_horse",
            delivery_style="voiceover_reflection",
            raw_input=(
                "I have a confession to make. I've been a product analyst for over 10 years, and most people in my life "
                "have no idea what I do. ... I've read every Agatha Christie novel. ... People lie to be polite. Data "
                "doesn't. ... Take Netflix when they launched House of Cards."
            ),
            approved_script=(
                "I've read every single Agatha Christie novel, and I drive my friends insane trying to guess the killer "
                "ten minutes into every movie.\n\n"
                "(beat)\n\n"
                "Which is probably why I accidentally spent ten years in product analytics — even though most people in "
                "my life still think I just stare at dashboards and pull SQL queries for executives.\n\n"
                "I slipped into tech because my roommates were UX designers. They'd run these elaborate interviews asking "
                "people what features they wanted in an app. And listening to them, it hit me: what people say they want "
                "and what they actually do with their thumbs are two completely different things.\n\n"
                "People lie to be polite. Data doesn't.\n\n"
                "To me, product analytics was never about math. It's playing detective with human psychology — following "
                "the little breadcrumbs people leave behind.\n\n"
                "Like when Netflix launched House of Cards. They didn't just drop one trailer and hope you clicked. They "
                "cut around ten different ones. If you watched David Fincher movies, you got a gritty psychological "
                "thriller. If you loved female-led films, your trailer centred the women in the show. They read your "
                "habits, guessed what you'd care about, and showed you the exact thing that made you hit play.\n\n"
                "Sure, some apps use that to keep you hooked. That's not why I'm here. I love the good side — "
                "understanding what people want, sometimes before they even realise it themselves, to build things they "
                "genuinely love.\n\n"
                "(beat)\n\n"
                "And my newest obsession? Bringing that exact detective work to the cafés, restaurants, and local studios "
                "I actually love.\n\n"
                "Follow along. I think you'll find something interesting."
            ),
            voice_notes=(
                "Opened on Sneha's unforgettable Agatha Christie quirk instead of a job-title confession. Connects "
                "playfully into UX roommates, 'People lie to be polite. Data doesn't.', and the 10 House of Cards trailers."
            ),
        ),
    ]


def render_voice_os_markdown(profile: VoiceProfile, samples: Sequence[VoiceSample]) -> str:
    """Render a clean, human-editable Markdown guide of Sneha's Voice OS."""
    s = profile.speaking_style
    lines: List[str] = [
        f"# Voice OS — {profile.display_name}",
        "",
        f"> {profile.identity_summary}",
        "",
        "## Core Values",
        "",
    ]
    for v in profile.core_values:
        lines.append(f"- {v}")

    lines.extend(
        [
            "",
            "## Speaking & Writing Style",
            "",
            f"- **Audience stance:** {s.audience_stance}",
            f"- **Cadence:** {s.cadence}",
            f"- **Sentence rhythm:** {s.sentence_rhythm}",
            f"- **Humor & vulnerability:** {s.humor_and_vulnerability}",
            f"- **Target WPM:** {s.target_wpm_range}",
            f"- **Energy:** {s.energy_note}",
            "",
            "## Structural Rules",
            "",
        ]
    )
    for r in profile.structural_rules:
        lines.append(f"- {r}")

    lines.extend(["", "## Signature Phrases", ""])
    for p in profile.signature_phrases:
        lines.append(f"- \"{p}\"")

    lines.extend(["", "## Banned Phrases (Anti-Slop & Anti-Jargon)", ""])
    for b in profile.banned_phrases:
        lines.append(f"- `{b}`")

    lines.extend(
        [
            "",
            "## Jargon → Plain Human Translations",
            "",
            "| Instead of saying... | Say it like Sneha... |",
            "|---|---|",
        ]
    )
    for src, dst in profile.jargon_translations.items():
        lines.append(f"| {src} | {dst} |")

    lines.extend(["", "## Per-Pillar Voice Dials", ""])
    for pillar, reg in profile.pillar_registers.items():
        lines.extend(
            [
                f"### `{pillar}`",
                f"- **Goal:** {reg.goal}",
                f"- **Energy:** {reg.energy} · **Target WPM:** {reg.target_wpm}",
                f"- **Opening:** {reg.opening_style}",
                f"- **Closing:** {reg.closing_style}",
            ]
        )
        if reg.example_angle:
            lines.append(f"- **Example angle:** {reg.example_angle}")
        lines.append("")

    if profile.tone_modes:
        lines.extend(["## Tone Modes (How You Want to Sound)", ""])
        for slug, tm in profile.tone_modes.items():
            lines.extend(
                [
                    f"### `{slug}` — {tm.label}",
                    f"- **Sound:** {tm.sound} · **Target WPM:** {tm.target_wpm}",
                    f"- **Best for:** {tm.best_for}",
                ]
            )
            if tm.pacing_note:
                lines.append(f"- **Pacing note:** {tm.pacing_note}")
            lines.append("")

    lines.extend(["## Seeded Voice Samples (Raw → Approved)", ""])
    for sample in samples:
        lines.extend(
            [
                f"### {sample.title} (`{sample.pillar}` · `{sample.delivery_style}`)",
                f"- **Key:** `{sample.sample_key}`",
                f"- **Voice notes:** {sample.voice_notes}",
                "",
                "**Approved script:**",
                "",
                *[f"> {ln}" if ln else ">" for ln in sample.approved_script.splitlines()],
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "*Edit `voice_os.json` directly, then run `infisical run -- script-intel voice sync` to update both this file and Supabase.*",
            "",
        ]
    )
    return "\n".join(lines)


def save_voice_os_files(
    profile: VoiceProfile,
    samples: Sequence[VoiceSample],
    voice_dir: Path,
) -> Tuple[Path, Path]:
    """Write canonical `voice_os.json` and human-readable `voice_os.md`."""
    voice_dir.mkdir(parents=True, exist_ok=True)
    json_path = voice_dir / "voice_os.json"
    md_path = voice_dir / "voice_os.md"

    payload = {
        "profile": profile.model_dump(mode="json"),
        "samples": [s.model_dump(mode="json") for s in samples],
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_voice_os_markdown(profile, samples), encoding="utf-8")
    return json_path, md_path


def load_voice_os(voice_dir: Path) -> Tuple[VoiceProfile, List[VoiceSample]]:
    """Load and Pydantic-validate `voice_os.json`."""
    json_path = voice_dir / "voice_os.json"
    data = json.loads(json_path.read_text(encoding="utf-8"))
    profile = VoiceProfile.model_validate(data["profile"])
    samples = [VoiceSample.model_validate(item) for item in data.get("samples", [])]
    return profile, samples


def build_voice_prompt_block(
    profile: VoiceProfile,
    pillar: Optional[PillarLiteral],
    samples: Sequence[VoiceSample],
    tone_mode: Optional[ToneModeLiteral] = None,
    max_samples: int = 2,
) -> str:
    """Render a tight, LLM-ready Voice OS prompt block for scriptwriting passes."""
    s = profile.speaking_style
    lines: List[str] = [
        f"VOICE OS: {profile.display_name}",
        f"Identity: {profile.identity_summary}",
        f"Audience stance: {s.audience_stance}",
        f"Cadence & rhythm: {s.cadence} {s.sentence_rhythm}",
        f"Humor & warmth: {s.humor_and_vulnerability}",
        f"Core values: {'; '.join(profile.core_values)}",
        f"Structural rules:\n" + "\n".join(f"- {r}" for r in profile.structural_rules),
        f"NEVER USE (banned phrases/jargon): {', '.join(profile.banned_phrases)}",
        "Jargon -> Plain human translations:\n"
        + "\n".join(f"- '{k}' -> '{v}'" for k, v in profile.jargon_translations.items()),
    ]

    if pillar and pillar in profile.pillar_registers:
        reg = profile.pillar_registers[pillar]
        lines.append(
            f"\nPILLAR REGISTER ({pillar}):\n"
            f"- Goal: {reg.goal}\n"
            f"- Energy: {reg.energy}\n"
            f"- Target WPM: {reg.target_wpm}\n"
            f"- Opening style: {reg.opening_style}\n"
            f"- Closing style: {reg.closing_style}"
        )

    if tone_mode and tone_mode in profile.tone_modes:
        tm = profile.tone_modes[tone_mode]
        lines.append(
            f"\nTONE MODE ({tone_mode} — {tm.label}):\n"
            f"- Sound: {tm.sound}\n"
            f"- Target WPM: {tm.target_wpm}\n"
            f"- Best for: {tm.best_for}\n"
            f"- Pacing note: {tm.pacing_note}"
        )

    prioritized: List[VoiceSample] = []
    if pillar and tone_mode:
        prioritized.extend(smp for smp in samples if smp.pillar == pillar and smp.tone_mode == tone_mode)
    if tone_mode:
        prioritized.extend(smp for smp in samples if smp.tone_mode == tone_mode and smp not in prioritized)
    if pillar:
        prioritized.extend(smp for smp in samples if smp.pillar == pillar and smp not in prioritized)
    prioritized.extend(smp for smp in samples if smp not in prioritized)
    chosen = prioritized[:max_samples]

    if chosen:
        lines.append("\nREFERENCE VOICE SAMPLES (match THIS tone and rhythm, never copy verbatim topic):")
        for idx, smp in enumerate(chosen, start=1):
            lines.append(
                f"\nSample {idx} [{smp.pillar} / {smp.delivery_style}]: {smp.title}\n"
                f"Why it sounds like her: {smp.voice_notes}\n"
                f"Approved script:\n{smp.approved_script}"
            )

    return "\n\n".join(lines)
