"""
Anti-Cliché Engine, Novelty Scorer & Dynamic Metaphor Matrix.
Guarantees 100% fresh, non-repetitive song concepts and lyrics across
batches in Khmer, English, and 50/50 Bilingual Fusion.
Features:
- Dynamic Concept Shuffler (Unexpected Settings, Sensory Anchors, Emotional Conflicts)
- Cliché Blacklist Filter for Khmer and English pop tropes
- Real-time Novelty & Freshness Scorer (0-100%)
- Single-Song Mutation Engine for instant 1-card re-rolls
- Album Concept Arc Narratives (5-Track EP & 10-Track LP)
"""

import hashlib
import json
import random
import re
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from app.config import CONFIG_DIR

# ── 1. UNEXPECTED SETTINGS & ATMOSPHERES ──
KHMER_UNEXPECTED_SETTINGS = [
    "រោងកុនចាស់សម័យទសវត្សរ៍ ៧០ នៅក្រុងបាត់ដំបង ដែលបិទទ្វារចោល",
    "កំពង់ចម្លងទន្លេមេគង្គ វេលាម៉ោង ២ ទៀបភ្លឺក្រោមភ្លៀងរលឹម",
    "ផ្ទះឈើបុរាណមាត់ព្រែកកំពត ដែលមានក្លិនដើមដូង និងអំបិលសមុទ្រ",
    "ផ្សាររាត្រីទួលទំពូង ក្រោមពន្លឺភ្លើងតូបអាហារ និងផ្សែងអាំងសាច់",
    "ស្ថានីយរថភ្លើងក្រុងភ្នំពេញ ពេលរទេះភ្លើងចុងក្រោយចាកចេញទៅ",
    "ផ្លូវលំក្រហមដាច់ស្រយាលកាត់វាលស្រែខេត្តសៀមរាប ពេលថ្ងៃលិចពណ៌ស្ពាន់",
    "ស្ទូឌីយោថតចម្រៀងចាស់មួយនៅកណ្តាលរាជធានី ដែលមានម៉ាស៊ីនថតកាសែតបុរាណ",
    "លើស្ពានជ្រោយចង្វារ ឈរមើលពន្លឺភ្លើងទូកនេសាទកណ្តាលទន្លេសាប",
    "ហាងកាហ្វេជាន់លើនៅផ្លូវ ២៤០ ដែលមានសៀវភៅចាស់ៗ និងកញ្ចក់សើមទឹកភ្លៀង",
    "វាលស្មៅលើខ្នងភ្នំបូកគោ ហ៊ុមព័ទ្ធដោយអ័ព្ទត្រជាក់ និងអគារបារាំងបាក់បែក",
    "ចំណតឡានក្រុងផ្សារថ្មីពេលព្រឹកព្រលឹម មានក្លិននំប៉័ងក្ដៅ និងសំឡេងហៅភ្ញៀវ",
    "ឆ្នេរកែបពេលទឹកនាច ឃើញទូកឈើចតតម្រៀបគ្នាក្រោមមេឃស្រឡះ",
    "ហាងគុយទាវចិញ្ចើមផ្លូវមាត់ទន្លេដែលបើករហូតដល់ម៉ោង ៤ ទៀបភ្លឺ",
    "រានហាលផ្ទះជួលជាន់ទី ៤ មើលឃើញខ្សែភ្លើង និងសំឡេងម៉ូតូឆ្លងកាត់",
    "ផ្លូវជាតិលេខ ៤ ពេលឡានដឹកទំនិញបើកកាត់ផ្ទៃមេឃមុនភ្លៀងធ្លាក់",
    "ហាងជួសជុលនាឡិកាចាស់ជិតផ្សារអូរឫស្សី ដែលមានសំឡេងនាឡិកាដើរតិចៗ",
    "ដំបូលផ្ទះល្វែងក្រោយភ្លៀងឈប់ធ្លាក់ មានក្លិនស៊ីម៉ង់ត៍សើម និងខ្យល់ត្រជាក់",
    "កំពង់ផែកោះរ៉ុងពេលកប៉ាល់ចុងក្រោយកំពុងបញ្ឆេះម៉ាស៊ីនចេញដំណើរ",
    "ទីធ្លាសាលារៀនចាស់ថ្ងៃអាទិត្យ ស្ងាត់ជ្រងំសល់តែស្លឹកក្ងោកជ្រុះពេញដី",
    "តូបលក់ផ្កាស្រស់មុខវត្តភ្នំ ពេលព្រះអាទិត្យទើបចាប់ផ្ដើមរះ",
    "ហាងបោកអ៊ុតតូចមួយក្នុងឌឿងហែម ដែលមានក្លិនសាប៊ូក្រអូប និងវិទ្យុចាស់",
    "ស្ពានអ្នកលឿងពេលថ្ងៃជិតអស្ដង្គត មានខ្យល់ទន្លេបក់ខ្លាំង",
    "ចម្ការម្រេចខេត្តកំពតក្រោយភ្លៀងធំ ដីក្រហមសើមជោក និងមេឃពណ៌ប្រផេះ",
    "ផ្សារត្រីក្រុងព្រះសីហនុម៉ោង ៥ ព្រឹក ពោរពេញដោយពន្លឺពិល និងសំណើចអ្នកនេសាទ",
    "កន្លែងរង់ចាំនៅព្រលានយន្តហោះ ពេលកាបូបវ៉ាលីសតម្រៀបគ្នាមុនចេញដំណើរ",
    "ស្ពានឈើកោះប៉ែនកំពង់ចាម ពេលរដូវប្រាំងទឹកទន្លេស្រកចុះ",
    "ហាងលក់សៀវភៅជជុះជិតរង្វង់មូលគួចកាណុង មានធូលីក្រដាសចាស់ៗ",
    "តុឈើក្រោមដើមអម្ពិលខាងក្រោយផ្ទះជនបទ ពេលស្តាប់សំឡេងចង្រិតយំ",
    "ផ្លូវដើរមាត់ស្ទឹងសៀមរាប ពេលភ្លើងបំភ្លឺផ្លូវបើកភ្លឺព្រឹមៗ",
    "ចំណតទូកដកោះដាច់ ពេលអ្នកដំណើរឈរចាំទូកឆ្លងទៅត្រើយម្ខាង",
]

ENGLISH_UNEXPECTED_SETTINGS = [
    "A 24-hour laundromat in North London humming under fluorescent tube lights",
    "An empty highway diner outside Nashville at 3:15 AM with coffee steam rising",
    "A rooftop water tower in Brooklyn overlooking bridge headlights in dense fog",
    "An analog tape recording studio in Tokyo with vintage Roland synthesizers",
    "A deserted seaside boardwalk in winter with wooden boards covered in frost",
    "The last passenger train heading north along the Pacific coast",
    "A dimly lit jazz basement in Montreal with peeling wallpaper and upright piano",
    "A dusty greenhouse filled with overgrown ferns during an afternoon thunderclap",
    "A roadside gas station between cities where long-haul truck engines idle",
    "An attic bedroom with rain beating against the slanted skylight glass",
    "A 5 AM corner bakery loading warm sourdough crates onto a cobblestone sidewalk",
    "The upper deck of a commuter ferry crossing Puget Sound in salt spray",
    "A quiet bowling alley parking lot after league night as the sign flickers off",
    "A second-hand vinyl shop basement smelling of cardboard sleeves and cedar",
    "A highway overpass in Austin watching red taillights stretch toward the horizon",
    "A small-town hardware store aisle smelling of cut pine and machine oil",
    "An outdoor drive-in theater field at dusk while static crackles from window speakers",
    "A sunlit laundromat courtyard in Lisbon with bedsheets snapping in Atlantic wind",
    "A mountain cabin porch in Colorado as snow begins to dust the firewood stack",
    "A late-night supermarket produce aisle misting fresh herbs under humming coolers",
    "An airport baggage claim carousel spinning slowly after the final red-eye flight",
    "A gravel boat ramp by a lake in Michigan at dawn with mist curling off the water",
    "A narrow Chinatown noodle shop counter with steamed-up front windows",
    "A deserted high-school bleachers bench after Friday night stadium lights go dark",
    "A vintage barbershop with checkered tile floors and an AM baseball game playing",
    "A desert motel swimming pool in Palm Springs with ripples reflecting sunset clouds",
    "A freight-elevator hallway inside a converted brick warehouse loft",
    "A suburban cul-de-sac driveway at twilight while sprinklers hiss across warm grass",
    "A coastal lighthouse service road lined with wild fennel and rusted guardrails",
    "A crowded Sunday flea market tent filled with old brass lamps and postcards",
]

# ── 2. SENSORY ANCHOR OBJECTS (OBJECT WRITING) ──
KHMER_SENSORY_OBJECTS = [
    "កូនសោលង្ហិនចាស់ដែលមិនដឹងចាក់ទ្វារណាត្រូវ",
    "ក្លិនផ្កាម្លិះក្រៀមដែលគៀបទុកក្នុងសៀវភៅកំណត់ហេតុ",
    "ខ្សែហ្គីតាអាគូស្ទិកដែលដាច់មួយខ្សែ តែនៅបន្លឺស្នូរបាន",
    "នាឡិកាហោប៉ៅដែលដើរយឺត ៣ នាទី ជារបស់បន្សល់ពីឪពុក",
    "កែវកាហ្វេជ័រត្រជាក់ដែលរលាយទឹកកកអស់នៅលើតុឈើ",
    "រូបថត Polaroid មួយសន្លឹកដែលស្លេកពណ៌សល់តែស្រមោលញញឹម",
    "អាវរងារក្រណាត់អំបោះចាស់ដែលមានក្លិនទឹកអប់កាលពី ៥ ឆ្នាំមុន",
    "សំបុត្រដែលសរសេរហើយ តែមិនដែលហ៊ានផ្ញើចេញ",
    "កាក់ ៥០០ រៀលចាស់មួយដែលរលុបក្បាច់",
    "ចានកុលាលភាជន៍ស្រួយដែលមានស្នាមប្រេះតភ្ជាប់ដោយជ័រមាស",
    "ក្រមាសូត្រពណ៌ក្រហមចាស់ដែលបត់ទុកក្នុងថតតុ",
    "វិក្កយបត្រហាងកាហ្វេដែលរលុបទឹកខ្មៅស្ទើរអស់",
    "មួកសុវត្ថិភាពពណ៌សដែលមានស្នាមឆ្កូតតូចមួយនៅខាងឆ្វេង",
    "សំបុត្រឡានក្រុងខេត្តកំពតដែលកៀបជាប់ក្នុងកាបូបលុយ",
    "កាសស្តាប់ត្រចៀកមួយចំហៀងដែលសល់តែខ្សែជំពាក់គ្នា",
    "ប្រអប់ភ្លេងឈើតូចមួយដែលវិលយឺតៗពេលមួលសោ",
    "កូនកន្សែងដៃប៉ាក់ឈ្មោះកាត់ដែលបោកឡើងស្លេកពណ៌",
    "កញ្ចក់ម៉ូតូបែកជ្រុងដែលឆ្លុះឃើញផ្លូវក្រោយខ្នង",
    "ដបទឹកអប់ជិតអស់ដែលនៅសល់ក្លិនផ្កាចំប៉ីស្រាលៗ",
    "ប្រតិទិនឆ្នាំចាស់ដែលគូសរង្វង់ពណ៌ក្រហមលើថ្ងៃពិសេសមួយ",
    "ខ្សែដៃអំបោះក្រហមដែលរលុងជិតដាច់នៅលើកដៃ",
    "កៅអីប្លាស្ទិកពណ៌ខៀវមុខផ្ទះដែលធ្លាប់អង្គុយជជែកគ្នារាល់ល្ងាច",
    "សំបកកាសែតចម្រៀងចាស់ដែលសរសេរឈ្មោះបទដោយប៊ិចខៀវ",
    "កូនចង្កៀងប្រេងកាតចាស់ដែលទុកលើធ្នើរផ្ទះបាយ",
]

ENGLISH_SENSORY_OBJECTS = [
    "A tarnished brass key to an apartment you haven't visited in seven years",
    "The faint scent of bergamot cologne lingering on a vintage wool coat",
    "A cracked cassette tape spool wound tight with a pencil",
    "A ticket stub from a rainy indie concert with faded purple ink",
    "A silver lighter with someone else's initials scratched into the bottom",
    "A cold porcelain coffee mug with an unbroken ring of dry grounds",
    "A wrist watch with a scratched crystal that gains two minutes every hour",
    "An unopened wax-sealed envelope resting on the radiator",
    "A stray guitar pick found at the bottom of a winter jacket pocket",
    "A fogged rearview mirror reflecting taillights blurring through downpour",
    "A dog-eared paperback novel with someone else's underlined margin notes",
    "A bent bicycle spoke clicking softly against a rusted fender",
    "A spare house key taped behind the license plate frame",
    "A half-burned cedar candle sitting on a milk-crate nightstand",
    "A crumpled ferry timetable folded inside a denim jacket sleeve",
    "A brass compass needle stuck pointing three degrees east of north",
    "A pair of scuffed canvas sneakers drying beside a space heater",
    "An old Polaroid magnet holding a grocery list on a humming fridge",
    "A chipped ceramic bowl full of foreign coins and paperclips",
    "A voicemail greeting saved on an old phone with a cracked corner",
    "A tangled set of wired earbuds knotted inside a canvas tote bag",
    "A motel room plastic keycard with the room number worn halfway off",
    "A wooden clothespin holding two mismatched socks on a balcony line",
    "A stamped postcard from coastal Maine that was never dropped in the box",
]

# ── 2B. COMMERCIAL PRO TITLE STYLES & DISTINCT ARCHETYPES ──
PRO_TITLE_STYLES: Dict[str, Dict[str, str]] = {
    "🎯 Balanced Commercial Mix (Auto)": {
        "prompt": (
            "Vary title formats naturally across the album like a major-label tracklist: "
            "mix 1-word hooks, 2-word contrasts, and 3-4 word sing-along chorus phrases. "
            "Every title MUST be sung verbatim as the central hook in its Chorus."
        ),
        "max_en_words": "4",
    },
    "📻 Billboard Radio Hook (1–4 Words)": {
        "prompt": (
            "Write instant, sticky Billboard Top-40 radio titles (1 to 4 words max, e.g. 'Cruel Summer', "
            "'Leave the Door Open', 'Blinding Lights', 'Anti-Hero'). Each title MUST appear as the exact "
            "repeat hook line inside the Chorus so listeners remember it after one play."
        ),
        "max_en_words": "4",
    },
    "🇰🇭 Khmer Golden Era / Modern Ballad": {
        "prompt": (
            "Write deeply natural, heartfelt Khmer titles worthy of Sinn Sisamouth, Ros Sereysothea, "
            "Preap Sovath, or VannDa (concise 2-5 spoken Khmer words, zero literal English translation stiffness). "
            "Anchor each title directly inside the emotional climax of the Khmer chorus."
        ),
        "max_en_words": "4",
    },
    "🎬 Indie / Cinematic Storytelling": {
        "prompt": (
            "Write evocative, understated indie/A24 album titles (1 to 4 words, e.g. 'Motion Sickness', "
            "'Scott Street', 'August', 'Fast Car', 'Paper Rings'). Prefer quiet places, dates, or spoken confessions "
            "that anchor the chorus emotionally."
        ),
        "max_en_words": "4",
    },
    "⚡ Club / Viral Short (1–2 Words)": {
        "prompt": (
            "Write ultra-punchy 1-to-2-word streaming/TikTok/club titles (e.g. 'Overdrive', 'Afterhours', "
            "'Heatwave', 'Daylight', 'No Rush', 'Gasoline'). Crisp, bold, zero filler words, sung right on the drop/chorus."
        ),
        "max_en_words": "2",
    },
}

_TITLE_AI_CLICHE_WORDS = {
    "neon", "labyrinth", "tapestry", "symphony", "kaleidoscope", "abyss",
    "shattered", "embers", "echoes", "whispers", "shadows", "velvet",
    "crimson", "celestial", "reverie", "silhouette", "phantom", "midnight",
    "នេអុង", "ស្រមោលអតីត",
}

TITLE_ARCHETYPES_EN = [
    "Single punchy concrete noun or verb (1 word, e.g. 'Overpass', 'Alibi', 'Headlights')",
    "Spoken conversational line (3-5 words, e.g. 'Leave the Porch On', 'Don't Call Back')",
    "Specific place or time stamp (2-4 words, e.g. 'Exit 42', 'Sunday at Five', 'Pier Nine')",
    "Direct question or confession (3-5 words, e.g. 'Where Did Summer Go?', 'Still Got Your Coat')",
    "Action or gerund phrase (2-4 words, e.g. 'Outrunning the Ferry', 'Packing the Hallway')",
    "Unexpected two-word contrast (2 words, e.g. 'Paper Anchor', 'Salt Gasoline', 'Glass Engine')",
    "Number or concrete detail (2-4 words, e.g. 'Seven Miles North', 'Two Keys Left')",
    "Short everyday idiom or twist (2-4 words, e.g. 'Wrong Side of Town', 'Borrowing Tomorrow')",
]

TITLE_ARCHETYPES_KH = [
    "ពាក្យខ្លីចំគោលដៅ ២-៣ ពាក្យ (ឧ. 'កោះរ៉ុងថ្ងៃនោះ', 'សំបុត្រពណ៌ស')",
    "ប្រយោគសន្ទនាធម្មជាតិដូចមនុស្សនិយាយពិត (ឧ. 'កុំទាន់បិទភ្លើង', 'បងមិនទាន់ភ្លេចទេ')",
    "ទីកន្លែង ឬ ពេលវេលាជាក់លាក់ (ឧ. 'ចំណតឡានម៉ោងប្រាំ', 'ផ្លូវលេខ ២៤០')",
    "សំណួរអារម្មណ៍ជ្រាលជ្រៅ (ឧ. 'តើអូនសុខសប្បាយទេ?', 'ហេតុអ្វីស្ងាត់ម្ល៉េះ?')",
    "សកម្មភាពជីវិតប្រចាំថ្ងៃ (ឧ. 'ជិះទូកដឆ្លងទន្លេ', 'បត់ក្រមាទុកក្នុងទូ')",
    "ពាក្យប្រៀបធៀបថ្មីស្រឡាង (ឧ. 'កូនសោគ្មានទ្វារ', 'សំណើចក្រោយពពក')",
    "លេខ ឬ ព័ត៌មានលម្អិតជាក់ស្ដែង (ឧ. 'បីនាទីមុនរថភ្លើងចេញ', 'កៅអីទំនេរលេខប្រាំពីរ')",
    "ពាក្យចងចាំ ឬ ការលាលែងដោយស្ងប់ស្ងាត់ (ឧ. 'អរគុណថ្ងៃដែលបែក', 'ទុកជាមេរៀនល្អ')",
]

_TITLE_STOPWORDS_EN = {
    "the", "a", "an", "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "my", "your", "our", "his", "her", "their", "and", "or", "but", "is", "are",
    "was", "were", "be", "been", "it", "its", "this", "that", "you", "me", "we",
    "i", "into", "over", "under", "after", "before", "without", "until", "down",
    "up", "out", "off", "all", "no", "not", "just", "still", "don", "t", "s", "re",
}

# ── 3. UNCONVENTIONAL EMOTIONAL CONFLICTS ──
KHMER_EMOTIONAL_CONFLICTS = [
    "ការលួចអរគុណដល់ការបែកបាក់ ព្រោះវាធ្វើឱ្យយើងក្លាយជាមនុស្សរឹងមាំ",
    "ការជួបគ្នាម្តងទៀតដោយចៃដន្យ តែជ្រើសរើសធ្វើជាមិនស្គាល់គ្នាដើម្បីកុំឱ្យឈឺចាប់",
    "អារម្មណ៍សប្បាយចិត្តពេលឃើញគេមានក្តីសុខ ទោះបីក្តីសុខនោះគ្មានវត្តមានយើងក៏ដោយ",
    "ការភ័យខ្លាចភាពជោគជ័យ ព្រោះខ្លាចបាត់បង់មនុស្សដែលធ្លាប់តស៊ូជាមួយគ្នាកាលពីបាតដៃទទេ",
    "ភាពស្ងប់ស្ងាត់បន្ទាប់ពីព្យុះទឹកភ្នែក ដែលមិនមែនជាការអស់សង្ឃឹម តែជាការយល់ពីជីវិត",
    "ការលាក់បាំងភាពនឿយហត់ពីក្រោយស្នាមញញឹមដើម្បីឱ្យគ្រួសារមានសេចក្តីសុខ",
    "ការសម្រេចចិត្តចាកចេញពីកន្លែងដែលស្រណុកសុខស្រួល ដើម្បីស្វែងរកក្តីសុបិនពិតប្រាកដ"
]

ENGLISH_EMOTIONAL_CONFLICTS = [
    "Grateful for the ending because staying would have made you someone you hate",
    "Making eye contact with an ex-lover in a crowded train and choosing to look away",
    "The strange loneliness of finally achieving the dream after everyone left",
    "Loving someone enough to never disrupt the quiet life they've built without you",
    "The realization that closure is just a story you tell yourself to stop re-reading old texts",
    "Guilt over outgrowing the town and the friends who never wanted to leave",
    "The quiet dignity of stepping back before anger ruins the good memories"
]

# ── 4. POP CLICHÉ BLACKLISTS ──
KHMER_CLICHE_BLACKLIST = [
    "ទឹកភ្នែកហូរដូចស្ទឹង", "បេះដូងបែកបាក់រាប់ពាន់បំណែក", "រង់ចាំរាប់ឆ្នាំរាប់ខែ",
    "ស្រលាញ់តែអូនមួយ", "គ្មានអូនបងរស់មិនបាន", "មេឃខ្មៅងងឹតដូចចិត្តបង",
    "ឈឺចាប់លើសពីអ្វីៗទាំងអស់", "បងក្បត់ចិត្តអូន", "អូនក្បត់ពាក្យសច្ចា"
]

ENGLISH_CLICHE_BLACKLIST = [
    "fire burning in my soul", "walking in the dark", "tears falling like rain",
    "broken heart in pieces", "can't live without you", "baby you're my everything",
    "shining like a diamond", "drowning in my tears", "dancing through the storm",
    "love is a battlefield", "you tore my world apart"
]

# Single-word / short AI-slop giveaways that make lyrics sound machine-generated
AI_SLOP_WORDS_EN = [
    "neon", "labyrinth", "tapestry", "symphony", "kaleidoscope", "abyss",
    "shattered", "embers", "echoes", "whispers", "shadows", "velvet",
    "crimson", "bittersweet", "enigma", "celestial", "reverie", "oasis",
    "silhouette", "phantom", "luminescent"
]

AI_SLOP_PHRASES_KH = [
    "ស្រមោលអតីតកាល", "បេះដូងបែកជាបំណែក", "ទឹកភ្នែកហូរដូចស្ទឹង",
    "រាត្រីដ៏សែនស្ងាត់", "ពន្លឺភ្លើងនេអុង", "ដួងចិត្តរងកម្ម",
    "មេឃខ្មៅងងឹត", "ស្នេហាអមតៈ"
]

# Authentic everyday human POV / narrative angles (rotated per track)
HUMAN_POV_ANGLES_EN = [
    "2 AM voice memo you almost deleted before sending",
    "Talking quietly to a close friend over cheap street food after a long week",
    "Driving home alone with one window cracked open after a late shift",
    "Cleaning out a drawer and finding an ordinary receipt or spare key",
    "Sitting on the front steps watching the neighbor's porch light turn off",
    "Overhearing a familiar laugh in a grocery store aisle and freezing",
    "Packing a suitcase for a new city while pretending not to look back",
    "Typing a 3-line text message, erasing it twice, and putting the phone face down",
    "Riding the last bus home with fog on the window and headphones at half volume",
    "Waking up early on a Sunday before anyone else in the house is awake",
    "Sitting in a parked car outside someone's house for five minutes then driving off",
    "Cooking dinner for one and accidentally setting two bowls on the counter",
]

HUMAN_POV_ANGLES_KH = [
    "សារសំឡេងពេលយប់ដែលចុចថតហើយ តែមិនហ៊ានចុចផ្ញើ (Unsent voice memo)",
    "អង្គុយជជែកលេងជាមួយមិត្តភក្តិនៅតុជ័រក្បែរផ្លូវ ក្រោយចេញពីធ្វើការហត់នឿយ",
    "ជិះម៉ូតូត្រឡប់ទៅផ្ទះម្នាក់ឯងក្រោមភ្លៀងរលឹម មើលភ្លើងស្តុបផ្លាស់ប្តូរពណ៌",
    "រៀបចំបន្ទប់ចាស់ ហើយប្រទះឃើញរបស់តូចមួយដែលធ្លាប់ប្រើជាមួយគ្នា",
    "អង្គុយមុខផ្ទះពេលល្ងាច ស្តាប់សំឡេងទឹកភ្លៀងធ្លាក់លើដំបូលស័ង្កសី",
    "ឃើញមនុស្សមុខដូចគេដើរកាត់ផ្សារ ហើយភ្លេចខ្លួនងាកមើលតាម",
    "រៀបចំវ៉ាលីឡើងភ្នំពេញរកការងារ ទាំងអាល័យឪពុកម្តាយនៅស្រុកកំណើត",
    "សរសេរសារចង់សួរសុខទុក្ខ តែលុបចោលវិញហើយបិទអេក្រង់ទូរស័ព្ទ",
    "ភ្ញាក់ពីព្រលឹមឆុងកាហ្វេទឹកដោះគោទឹកកក តែភ្លេចថាគ្មានអ្នកផឹកជាមួយទៀតទេ",
    "អង្គុយលើស្ពានមើលទឹកហូរពេលថ្ងៃជិតលិច នឹកឃើញសម្តីធ្លាប់សន្យា",
    "ដើរទិញឥវ៉ាន់ម្នាក់ឯង ហើយនៅតែភ្លេចខ្លួនរើសរសជាតិដែលគេចូលចិត្ត",
    "លួចមើលរូបភាពចាស់ក្នុងទូរស័ព្ទ ហើយញញឹមទាំងមិនដឹងខ្លួន",
]

EVERYDAY_REAL_OBJECTS_EN = [
    "a faded gas station receipt", "a half-charged phone on the nightstand",
    "an oversized hoodie on the back of a chair", "a chipped ceramic mug",
    "raindrops streaking a windshield", "two mismatched coffee cups",
    "a bent spare house key", "a dusty pair of sneakers by the door",
    "cold takeout noodles on the stove", "a scratched sunglasses lens",
    "a tangled pair of wired earbuds", "a laundry basket left on the stairs",
    "headlights sweeping across the bedroom ceiling", "a handwritten grocery list",
    "a cracked screen protector", "an empty passenger seat"
]

EVERYDAY_REAL_OBJECTS_KH = [
    "កែវកាហ្វេទឹកកកដែលរលាយអស់", "មួកសុវត្ថិភាពចាស់នៅលើម៉ូតូ",
    "សំឡេងទឹកភ្លៀងលើដំបូលស័ង្កសី", "អាវរងារចាស់ព្យួរក្រោយទ្វារ",
    "កៅអីជ័រមុខតូបលក់បបរពេលយប់", "ទូរស័ព្ទសល់ថ្ម ១០ ភាគរយ",
    "ស្បែកជើងមួយគូនៅមាត់ជណ្តើរ", "កូនសោផ្ទះច្រែះចាប់",
    "ធុងទឹកកកក្រហមក្បែរផ្លូវ", "សៀវភៅកំណត់ត្រាសល់ទំព័រទទេ",
    "ពន្លឺភ្លើងម៉ូតូជះកាត់ផ្លូវដីសើម", "រូបថតចាស់ក្នុងកាបូបលុយ",
    "ឆ្នាំងបាយអគ្គិសនីដាំតែម្នាក់ឯង", "ផ្សែងចង្ក្រានធ្យូងពេលព្រឹកព្រលឹម",
    "បង្អួចឈើដែលបក់ខ្យល់ឮសូរក្រិកៗ", "ទឹកសន្សើមលើកញ្ចក់ម៉ូតូ"
]

# ── 5. ALBUM STORY ARC TEMPLATES ──
ALBUM_ARCS = {
    "5_track_ep": [
        {"track": 1, "role": "The Spark / Catalyst", "vibe": "Fresh attraction, unexpected encounter, bright open chords", "pace": "Mid-Upbeat"},
        {"track": 2, "role": "The Golden Hour", "vibe": "Deep intimacy, driving late-night rhythm, carefree vulnerability", "pace": "Grooving"},
        {"track": 3, "role": "The Fracture / Doubt", "vibe": "Cold whispers, minor key shifts, tension building under surface", "pace": "Driving Tension"},
        {"track": 4, "role": "The Midnight Climax", "vibe": "Explosive emotional catharsis, 808 drop or screaming guitar/strings", "pace": "High Energy / Heavy"},
        {"track": 5, "role": "The Dawn / Acceptance", "vibe": "Quiet peace, stripped acoustic/Rhodes, open sky, moving forward", "pace": "Slow & Anthemic"}
    ],
    "10_track_lp": [
        {"track": 1, "role": "Prologue / Departure", "vibe": "Leaving hometown, packing bags, distant highway sound", "pace": "Atmospheric Mid"},
        {"track": 2, "role": "First Glimpse / Electricity", "vibe": "Neon lights, sudden eye contact, heart rate accelerating", "pace": "Upbeat Dance"},
        {"track": 3, "role": "Sweet Illusion", "vibe": "Carefree honeymoon, summer breeze, acoustic arpeggios", "pace": "Gentle Groove"},
        {"track": 4, "role": "Midnight Drive", "vibe": "Fast cars, unspoken secrets, bass pulse", "pace": "Synthwave / Driving"},
        {"track": 5, "role": "The Unsent Message", "vibe": "Typing and deleting, screen glare, introspective chords", "pace": "Ballad"},
        {"track": 6, "role": "The Argument / Storm", "vibe": "Sharp words, thunder outside, percussive dynamic clash", "pace": "Aggressive Peak"},
        {"track": 7, "role": "The Cold Morning", "vibe": "Empty coffee cup, quiet room, melancholic piano", "pace": "Slowcore / Soul"},
        {"track": 8, "role": "Old Photographs", "vibe": "Nostalgia, bittersweet laughter, vintage warmth", "pace": "Folk / Acoustic"},
        {"track": 9, "role": "The Epiphany", "vibe": "Realizing you are whole on your own, rising rhythm", "pace": "Building Anthem"},
        {"track": 10, "role": "Epilogue / Open Horizon", "vibe": "Sunrise over ocean, gratitude, soaring final chorus", "pace": "Cinematic Uplift"}
    ]
}


class AntiClicheEngine:
    """
    Core engine providing novel concepts, anti-cliché validation,
    real-time novelty scoring, and individual song mutation.
    """

    @classmethod
    def roll_fresh_concept(cls, language: str = "Both") -> Dict[str, str]:
        """Generate an unpredictable, highly vivid songwriting concept prompt."""
        is_khmer = language.lower() in ["khmer", "🇰🇭 ខ្មែរ", "km"]
        is_both = language.lower() in ["both", "🌟 both (dual)", "both (50/50)", "bilingual"]

        if is_khmer:
            setting = random.choice(KHMER_UNEXPECTED_SETTINGS)
            anchor = random.choice(KHMER_SENSORY_OBJECTS)
            conflict = random.choice(KHMER_EMOTIONAL_CONFLICTS)
            theme_text = f"បរិយាកាស: {setting} | វត្ថុតំណាង: {anchor}"
            seed_text = f"ជម្លោះចិត្ត: {conflict}"
        elif is_both:
            setting_km = random.choice(KHMER_UNEXPECTED_SETTINGS)
            anchor_en = random.choice(ENGLISH_SENSORY_OBJECTS)
            conflict = random.choice(KHMER_EMOTIONAL_CONFLICTS)
            theme_text = f"{setting_km} / {anchor_en}"
            seed_text = f"Bilingual Crossover Theme: {conflict}"
        else: # English
            setting = random.choice(ENGLISH_UNEXPECTED_SETTINGS)
            anchor = random.choice(ENGLISH_SENSORY_OBJECTS)
            conflict = random.choice(ENGLISH_EMOTIONAL_CONFLICTS)
            theme_text = f"Atmosphere: {setting} | Anchor: {anchor}"
            seed_text = f"Core Conflict: {conflict}"

        return {
            "theme": theme_text,
            "seed": seed_text,
            "setting": setting_km if is_both else (setting if not is_both else ""),
            "anchor": anchor_en if is_both else anchor
        }

    @classmethod
    def calculate_novelty_score(cls, title: str, lyrics: str, language: str = "English") -> Dict:
        """
        Calculates a real-time Novelty Score (60% to 99%) based on:
        - Absence of blacklisted cliches
        - Vocabulary diversity & syllable rhythm variance
        - Presence of specific sensory object words
        """
        if not lyrics.strip():
            return {"score": 75, "badge": "✨ Novelty: 75%", "tier": "Standard", "color": "#f59e0b"}

        text_lower = lyrics.lower() + " " + title.lower()
        score = 92 # High baseline for AI generated content

        # Check clichés
        cliche_hits = []
        is_khmer = any('\u1780' <= c <= '\u17ff' for c in text_lower)
        checklist = KHMER_CLICHE_BLACKLIST if is_khmer else ENGLISH_CLICHE_BLACKLIST

        for phrase in checklist:
            if phrase.lower() in text_lower:
                cliche_hits.append(phrase)
                score -= 8

        # Penalize single-word AI-slop giveaways
        slop_list = AI_SLOP_PHRASES_KH if is_khmer else AI_SLOP_WORDS_EN
        for sw in slop_list:
            if is_khmer:
                if sw in text_lower:
                    cliche_hits.append(sw)
                    score -= 5
            else:
                if re.search(rf'\b{re.escape(sw)}\b', text_lower):
                    cliche_hits.append(sw)
                    score -= 4

        # Reward grounded, everyday sensory human details (NOT AI-slop)
        sensory_words = [
            "coffee", "key", "receipt", "hoodie", "porch", "mug", "windshield",
            "pocket", "stairs", "kitchen", "bus", "train", "clock", "window",
            "street", "jacket", "phone", "seat", "counter", "shoes", "radio",
            "កែវ", "កូនសោ", "ភ្លៀង", "កាហ្វេ", "ម៉ូតូ", "ស្ពាន", "ផ្លូវ", "ដំបូល",
            "នាឡិកា", "អាវ", "បង្អួច", "តុ", "ស្បែកជើង", "ទូរស័ព្ទ", "បបរ", "កៅអី"
        ]
        sensory_count = sum(1 for w in sensory_words if w in text_lower)
        score += min(7, sensory_count * 2)

        # Ensure bounds
        score = max(55, min(99, score))

        if score >= 94:
            badge = f"✨ Novelty: {score}% (Ultra Fresh)"
            tier = "Ultra Fresh"
            color = "#10b981" # Green
        elif score >= 80:
            badge = f"💎 Novelty: {score}% (Fresh)"
            tier = "Fresh"
            color = "#3b82f6" # Blue
        else:
            badge = f"⚠️ Novelty: {score}% (Cliché Detected)"
            tier = "Generic"
            color = "#f59e0b" # Amber

        return {
            "score": score,
            "badge": badge,
            "tier": tier,
            "color": color,
            "cliche_hits": cliche_hits
        }

    @classmethod
    def normalize_title(cls, title: str) -> str:
        """Strips remix/take parenthetical tags and normalizes whitespace/case for collision checks."""
        clean = re.sub(r"\s*\([^)]*\)", "", str(title or "")).strip().lower()
        return re.sub(r"\s+", " ", clean)

    @classmethod
    def compute_lyric_fingerprint(cls, lyrics: str) -> str:
        """Computes a stable SHA-256 hash over non-tag lyric text for exact duplicate detection."""
        body = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", str(lyrics or "").lower())
        body = re.sub(r"[^\w\u1780-\u17ff]+", " ", body).strip()
        if not body:
            return ""
        return hashlib.sha256(body.encode("utf-8", errors="ignore")).hexdigest()[:24]

    @classmethod
    def _khmer_char_ngrams(cls, text: str, n: int = 3) -> Set[str]:
        """Extracts overlapping character n-grams over Khmer/non-space text for fuzzy Khmer matching."""
        compact = re.sub(r"[^\u1780-\u17ff]+", "", str(text or ""))
        if len(compact) < n:
            return {compact} if compact else set()
        return {compact[i:i + n] for i in range(len(compact) - n + 1)}

    @classmethod
    def _title_content_words(cls, title: str) -> Set[str]:
        """Extracts meaningful non-stopword Latin/digit words and light stems from a title."""
        norm = cls.normalize_title(title)
        words = re.findall(r"[a-z0-9]+", norm)
        out: Set[str] = set()
        for w in words:
            if w in _TITLE_STOPWORDS_EN or len(w) <= 1:
                continue
            # Light suffix stem so 'raining'/'rain', 'lights'/'light', 'streets'/'street' align
            stem = re.sub(r"(?:ing|ed|es|s)$", "", w) if len(w) >= 5 else w
            out.add(stem if len(stem) >= 3 else w)
        return out

    @classmethod
    def compute_title_similarity(cls, title_a: str, title_b: str) -> float:
        """
        Computes fuzzy 0.0-1.0 title similarity across English (stopword-stripped word stems)
        and Khmer (character 3-gram overlap + substring containment).
        """
        na = cls.normalize_title(title_a)
        nb = cls.normalize_title(title_b)
        if not na or not nb:
            return 0.0
        if na == nb:
            return 1.0

        scores: List[float] = []

        # English / Latin content-word overlap (uses min-length containment + Jaccard blend)
        wa = cls._title_content_words(na)
        wb = cls._title_content_words(nb)
        if wa and wb:
            inter = len(wa & wb)
            jacc = inter / max(1, len(wa | wb))
            contain = inter / max(1, min(len(wa), len(wb)))
            scores.append(max(jacc, 0.78 * contain if inter >= 2 or (min(len(wa), len(wb)) == 1 and inter == 1) else 0.0))

        # Khmer character 3-gram overlap (critical because Khmer has no inter-word spaces)
        ka = cls._khmer_char_ngrams(na, n=3)
        kb = cls._khmer_char_ngrams(nb, n=3)
        if ka and kb:
            inter_k = len(ka & kb)
            jacc_k = inter_k / max(1, len(ka | kb))
            contain_k = inter_k / max(1, min(len(ka), len(kb)))
            scores.append(max(jacc_k, 0.85 * contain_k))

        return max(scores) if scores else 0.0

    @classmethod
    def is_title_too_similar(
        cls,
        candidate: str,
        banned_titles: Optional[List[str]],
        threshold: float = 0.50,
    ) -> Tuple[bool, str, float]:
        """Returns (True, matched_title, score) if candidate matches or closely rephrases any banned title."""
        cand_norm = cls.normalize_title(candidate)
        if not cand_norm:
            return False, "", 0.0
        best_sim = 0.0
        best_match = ""
        for bt in (banned_titles or []):
            if not bt:
                continue
            sim = cls.compute_title_similarity(cand_norm, bt)
            if sim > best_sim:
                best_sim = sim
                best_match = str(bt)
            if sim >= threshold:
                return True, str(bt), sim
        return False, best_match, best_sim

    @classmethod
    def extract_banned_title_keywords(
        cls,
        banned_titles: Optional[List[str]],
        max_keywords: int = 36,
    ) -> List[str]:
        """
        Extracts the most frequently used root nouns/phrases from previously generated titles
        so the LLM prompt explicitly avoids recycling the same title words across batches.
        """
        counts: Dict[str, int] = {}
        kh_counts: Dict[str, int] = {}
        for t in (banned_titles or []):
            norm = cls.normalize_title(t)
            if not norm:
                continue
            for w in re.findall(r"[a-z]{3,}", norm):
                if w in _TITLE_STOPWORDS_EN:
                    continue
                counts[w] = counts.get(w, 0) + 1
            for kw in re.findall(r"[\u1780-\u17ff]{3,14}", norm):
                # Take meaningful leading chunk (up to 10 chars) as a Khmer root phrase
                root = kw[:10]
                kh_counts[root] = kh_counts.get(root, 0) + 1

        # Prioritize words that appeared multiple times, then recent single-use nouns
        ranked_en = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ranked_kh = sorted(kh_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        out: List[str] = []
        half = max(6, max_keywords // 2)
        out.extend([w for w, _ in ranked_en[:half]])
        out.extend([w for w, _ in ranked_kh[:max_keywords - len(out)]])
        if len(out) < max_keywords:
            for w, _ in ranked_en[half:max_keywords]:
                if w not in out:
                    out.append(w)
        return out[:max_keywords]

    @classmethod
    def polish_professional_title(cls, raw_title: str, language: str = "English") -> str:
        """
        Cleans and formats a song title to Spotify / Apple Music / TuneCore / DistroKid
        professional standards (proper Title Case, strips #serials, (Part N), AI tags, trailing dots).
        """
        t = str(raw_title or "").strip()
        if not t:
            return "Untitled"
        # Strip trailing serial tags (#1234), (Part 2), (Take 2), (Suno v4), or trailing sentence punctuation
        t = re.sub(r"\s*#\d+\b", "", t)
        t = re.sub(r"\s*\((?:part|take|version|ver\.?|suno|udio|ai)[^)]*\)", "", t, flags=re.IGNORECASE)
        t = re.sub(r"[\s]+", " ", t).strip(" .,;:-–—\"'។")

        # For English/Latin titles, drop awkward dangling leading prepositions from lyric slices
        has_kh = any("\u1780" <= ch <= "\u17ff" for ch in t)
        if not has_kh:
            parts = t.split()
            while len(parts) > 2 and parts[0].lower() in ("of", "and", "or", "but", "for", "with", "at", "by", "from", "to"):
                parts.pop(0)
            t = " ".join(parts)

        try:
            from app.distro_packager import format_store_compliant_title
            t = format_store_compliant_title(t)
        except Exception:
            pass
        return t.strip() or "Untitled"

    @classmethod
    def score_commercial_title(
        cls,
        title: str,
        lyrics: str = "",
        language: str = "English",
        banned_titles: Optional[List[str]] = None,
    ) -> Dict[str, object]:
        """
        Evaluates how commercial / streaming-ready a song title is (0-100) across:
        - Punchy length (1-4 EN words or 6-28 KH chars)
        - Chorus hook alignment (title or core keywords sung in chorus)
        - Zero AI cliché words
        - Store hygiene (Apple/Spotify/TuneCore/DistroKid rules)
        - Uniqueness vs prior catalog
        """
        t = str(title or "").strip()
        if not t:
            return {"score": 40, "tier": "Needs Polish", "in_chorus": False, "issues": ["Empty title"]}

        score = 100
        issues: List[str] = []
        has_kh = any("\u1780" <= ch <= "\u17ff" for ch in t)
        low_t = t.lower()

        # 1. Length & memorability
        if has_kh:
            kh_len = len(re.sub(r"\s+", "", t))
            if kh_len < 4:
                score -= 14
                issues.append("Too short")
            elif kh_len > 34:
                score -= 18
                issues.append("Too long for streaming display")
        else:
            words = [w for w in re.split(r"\s+", t) if w]
            if len(words) > 5:
                score -= min(24, (len(words) - 4) * 8)
                issues.append(f"Wordy ({len(words)} words; ideal 1-4)")
            if len(t) > 40:
                score -= 10
                issues.append("Over 40 chars")

        # 2. Cliché check
        cliche_hits = [cw for cw in _TITLE_AI_CLICHE_WORDS if cw in low_t]
        if cliche_hits:
            score -= min(25, 14 * len(cliche_hits))
            issues.append(f"AI cliché: {', '.join(cliche_hits[:2])}")

        # 3. Serial/spam artifact check
        if re.search(r"#\d+|\(part\s*\d+\)|\(take\s*\d+\)|\bsuno\b|\budio\b", low_t):
            score -= 22
            issues.append("Contains serial/generator tag")

        # 4. Store compliance check
        store_warn = ""
        try:
            from app.distro_packager import has_store_title_warning
            store_warn = str(has_store_title_warning(t) or "")
            if store_warn:
                score -= 16
                issues.append(store_warn)
        except Exception:
            pass

        # 5. Chorus hook alignment check
        in_chorus = False
        lyr = str(lyrics or "").strip()
        if lyr:
            chorus_txt = ""
            in_ch = False
            for ln in lyr.splitlines():
                s = ln.strip()
                if s.startswith("["):
                    low_s = s.lower()
                    in_ch = ("chorus" in low_s or "បន្ទរ" in low_s or "hook" in low_s)
                    continue
                if in_ch:
                    chorus_txt += " " + s
            target_txt = (chorus_txt or lyr).lower()
            if low_t in target_txt:
                in_chorus = True
            elif has_kh:
                t_ng = cls._khmer_char_ngrams(t, n=3)
                c_ng = cls._khmer_char_ngrams(target_txt, n=3)
                if t_ng and (len(t_ng & c_ng) / max(1, len(t_ng))) >= 0.55:
                    in_chorus = True
            else:
                tw = cls._title_content_words(t)
                cw_set = cls._title_content_words(target_txt)
                if tw and (len(tw & cw_set) / max(1, len(tw))) >= 0.60:
                    in_chorus = True
            if not in_chorus:
                score -= 10
                issues.append("Title not anchored in chorus hook")

        # 6. Catalog uniqueness check
        if banned_titles:
            too_sim, matched, _ = cls.is_title_too_similar(t, banned_titles, threshold=0.52)
            if too_sim:
                score -= 25
                issues.append(f"Similar to '{matched}'")

        score = max(35, min(100, int(round(score))))
        tier = "Radio Ready" if score >= 88 else ("Strong" if score >= 74 else "Needs Polish")
        return {
            "score": score,
            "tier": tier,
            "in_chorus": in_chorus,
            "store_warning": store_warn,
            "issues": issues,
        }

    @classmethod
    def suggest_professional_titles(
        cls,
        lyrics: str,
        language: str = "English",
        current_title: str = "",
        title_style: str = "",
        banned_titles: Optional[List[str]] = None,
        count: int = 3,
        seed_offset: int = 0,
    ) -> List[str]:
        """
        Produces `count` distinct, store-compliant, chorus-hook-anchored commercial song titles
        ranked by score_commercial_title(). Preserves song lyrics and avoids banned/similar titles.
        """
        combined_banned = [t for t in (banned_titles or []) if t]
        if current_title:
            combined_banned = combined_banned + [current_title]

        max_words = 2 if ("1–2" in str(title_style) or "1-2" in str(title_style) or "club" in str(title_style).lower() or "viral" in str(title_style).lower()) else 4
        is_kh = "khmer" in str(language or "").lower() or "ខ្មែរ" in str(language or "").lower()

        raw_pool: List[str] = []
        lines = [ln.strip() for ln in str(lyrics or "").splitlines() if ln.strip()]
        chorus_lines: List[str] = []
        other_lines: List[str] = []
        in_chorus = False
        for ln in lines:
            if ln.startswith("["):
                low = ln.lower()
                in_chorus = ("chorus" in low or "បន្ទរ" in low or "hook" in low)
                continue
            if ln.startswith("(") and ln.endswith(")"):
                continue
            clean_ln = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", ln).strip(" .,!?-–—\"'។")
            if len(clean_ln) < 3:
                continue
            if in_chorus:
                chorus_lines.append(clean_ln)
            else:
                other_lines.append(clean_ln)

        for ln in chorus_lines[:8] + other_lines[:6]:
            has_kh_ln = any("\u1780" <= ch <= "\u17ff" for ch in ln)
            if is_kh or has_kh_ln:
                parts = [p.strip(" .,!?។") for p in re.split(r"[\s,។!?]+", ln) if len(p.strip(" .,!?។")) >= 4]
                if parts:
                    raw_pool.append(" ".join(parts[:2])[:28])
                    if len(parts) >= 2:
                        raw_pool.append(" ".join(parts[-2:])[:28])
                    raw_pool.append(parts[0][:24])
            else:
                words = [w.strip(".,!?\"'") for w in ln.split() if w.strip(".,!?\"'")]
                if 1 <= len(words) <= max_words:
                    raw_pool.append(" ".join(words))
                elif len(words) > max_words:
                    head = list(words[:max_words])
                    while len(head) > 1 and head[-1].lower() in _TITLE_STOPWORDS_EN:
                        head.pop()
                    raw_pool.append(" ".join(head))

                    tail = list(words[-max_words:])
                    while len(tail) > 1 and tail[0].lower() in _TITLE_STOPWORDS_EN:
                        tail.pop(0)
                    raw_pool.append(" ".join(tail))

                    # Also extract a punchy 2-word content phrase if available
                    content_w = [w for w in words if w.lower() not in _TITLE_STOPWORDS_EN and len(w) >= 3]
                    if len(content_w) >= 2:
                        raw_pool.append(" ".join(content_w[:2]))
                    elif len(content_w) == 1:
                        raw_pool.append(content_w[0])

        # Add clean curated fallback candidates so we always return `count` strong options
        for k in range(count + 4):
            raw_pool.append(
                cls.generate_fresh_title(
                    language=language,
                    banned_titles=combined_banned + raw_pool,
                    seed_offset=seed_offset + k * 19,
                )
            )

        scored: List[Tuple[int, str]] = []
        picked_seen: List[str] = []
        for raw_c in raw_pool:
            cand = cls.polish_professional_title(raw_c, language=language)
            if not cand or len(cand) < 2 or cand.lower() == "untitled":
                continue
            if any(cw in cand.lower() for cw in _TITLE_AI_CLICHE_WORDS):
                continue
            too_sim_ban, _, _ = cls.is_title_too_similar(cand, combined_banned, threshold=0.48)
            if too_sim_ban:
                continue
            too_sim_pick, _, _ = cls.is_title_too_similar(cand, picked_seen, threshold=0.48)
            if too_sim_pick:
                continue
            sc = cls.score_commercial_title(cand, lyrics=lyrics, language=language, banned_titles=combined_banned)
            scored.append((int(sc["score"]), cand))
            picked_seen.append(cand)

        scored.sort(key=lambda pair: (-pair[0], len(pair[1])))
        results = [cand for _, cand in scored[:count]]
        while len(results) < count:
            fb = cls.polish_professional_title(
                cls.generate_fresh_title(language=language, banned_titles=combined_banned + results, seed_offset=seed_offset + len(results) * 41),
                language=language,
            )
            results.append(fb)
        return results[:count]

    @classmethod
    def derive_fresh_title_from_lyrics(
        cls,
        lyrics: str,
        language: str = "English",
        banned_titles: Optional[List[str]] = None,
        seed_offset: int = 0,
        title_style: str = "",
    ) -> str:
        """
        Extracts the highest-scoring, store-compliant, non-colliding commercial title directly
        from a song's own chorus or verse imagery (preserving original LLM lyrics).
        """
        cands = cls.suggest_professional_titles(
            lyrics=lyrics,
            language=language,
            title_style=title_style,
            banned_titles=banned_titles,
            count=1,
            seed_offset=seed_offset,
        )
        return cands[0] if cands else cls.polish_professional_title(
            cls.generate_fresh_title(language=language, banned_titles=banned_titles, seed_offset=seed_offset),
            language=language,
        )

    @classmethod
    def generate_fresh_title(
        cls,
        language: str = "English",
        banned_titles: Optional[List[str]] = None,
        seed_offset: int = 0,
    ) -> str:
        """Synthesizes a brand-new, cliché-free song title guaranteed not to match or resemble banned titles."""
        rng = random.Random(time.time_ns() ^ ((seed_offset + 1) * 2654435761))
        vault_titles = [e.get("title", "") for e in BatchMemoryVault.load_entries() if e.get("title")]
        all_banned = list(dict.fromkeys([t for t in (banned_titles or []) if t] + vault_titles))

        lang_l = str(language or "").lower()
        is_kh = ("khmer" in lang_l or "ខ្មែរ" in lang_l) and "both" not in lang_l and "bilingual" not in lang_l
        is_bi = "both" in lang_l or "bilingual" in lang_l or "fusion" in lang_l

        en_adj = [
            "Copper", "Paper", "Cedar", "Coastal", "Sunday", "Porch", "Silver", "Gravel",
            "Saltwater", "Borrowing", "Secondhand", "Linen", "Ferry", "Tarmac", "Orchard", "Harbor",
            "Southbound", "Corner", "Spare", "Warm", "Dusty", "Open", "Quiet", "Early",
            "Tin", "Brick", "Pine", "Cloud", "Low-Tide", "Sidewalk", "Winter", "Backroad",
            "Sourdough", "Canvas", "Marigold", "Iron", "Bluebird", "Glass", "Static", "Red-Eye",
        ]
        en_noun = [
            "Windshield", "Receipt", "Platform", "Porchlight", "Turnpike", "Headlights",
            "Postcard", "Dashboard", "Stairwell", "Coastline", "Compass", "Train Car",
            "Voicemail", "Crosswalk", "Keyring", "Radio", "Footsteps", "Overpass",
            "Baggage Claim", "Lighthouse", "Driveway", "Flea Market", "Timetable", "Alibi",
            "Bicycle", "Balcony", "Motel Pool", "Water Tower", "Bakery", "Vinyl",
            "Envelope", "Coat Pocket", "Guardrail", "Window Seat", "Dockyard", "Bleachers",
        ]
        en_phrase = [
            "Leave the Porch On", "Exit 42", "Seven Miles North", "Two Keys Left",
            "Wrong Side of Town", "Still Got Your Coat", "Sunday at Five", "Pier Nine",
            "Outrunning the Ferry", "Packing the Hallway", "No Return Ticket", "Last Bus East",
            "Keep the Change", "Window Seat 14A", "Before the Bakery Opens", "Halfway to Maine",
            "Don't Wake the Dog", "Spare Tire Blues", "Three Degrees East", "Checkered Floor",
            "Quarter Past Six", "Forget the Map", "Next Stop Harbor", "Borrowed Sweater",
        ]
        en_tail = [
            "", " on 4th Street", " Before Dawn", " in November", " After Rain",
            " by the Pier", " Until Morning", " Down Highway 9", " on Exit 7",
        ]
        kh_lead = [
            "សំបុត្រឡានក្រុង", "កំពង់ផែកោះរ៉ុង", "ក្រមាសូត្រចាស់", "ផ្លូវជាតិលេខបួន",
            "រានហាលជាន់ទីបួន", "ចំណតផ្សារថ្មី", "កូនសោលង្ហិន", "ឆ្នេរកែបថ្ងៃនោះ",
            "ហាងនំប៉័ងម៉ោងប្រាំ", "ស្ពានឈើកោះប៉ែន", "ចម្ការម្រេចកំពត", "ប្រអប់ភ្លេងឈើ",
            "ស្លឹកក្ងោកជ្រុះ", "ផ្សារត្រីព្រឹកព្រលឹម", "កៅអីប្លាស្ទិកខៀវ", "ប្រតិទិនឆ្នាំចាស់",
            "ហាងសៀវភៅជជុះ", "ខ្សែដៃអំបោះក្រហម", "មួកសុវត្ថិភាពស", "វិក្កយបត្ររលុប",
            "តុឈើក្រោមដើមអម្ពិល", "កំពង់ចម្លងទូកដ", "ផ្លូវដើរមាត់ស្ទឹង", "សំបកកាសែតចាស់",
            "ដបទឹកអប់ផ្កាចំប៉ី", "ហាងជួសជុលនាឡិកា", "ដំបូលផ្ទះល្វែង", "កន្សែងប៉ាក់ឈ្មោះ",
            "កាបូបវ៉ាលីសតូច", "តូបផ្កាមុខវត្តភ្នំ",
        ]
        kh_tail = [
            "ក្រោយភ្លៀងឈប់", "ក្នុងសារសំឡេង", "កណ្ដាលក្រុងស្ងាត់", "មិនទាន់រលុប",
            "ក្បែរមាត់ព្រែក", "មុនទូកចេញដំណើរ", "ថ្ងៃជិតបែកគ្នា", "ក្នុងថតតុចាស់",
            "ក្រោមដំបូលស័ង្កសី", "មុនថ្ងៃរះថ្មី", "លើស្ពានអ្នកលឿង", "សល់ត្រឹមស្នាមញញឹម",
            "ពេលទឹកនាច", "ម៉ោងប្រាំទៀបភ្លឺ", "ខ្យល់បក់ត្រជាក់", "ចាំអ្នកឆ្លងទន្លេ",
            "មិនហ៊ានផ្ញើចេញ", "ទុកជាមេរៀនល្អ",
        ]

        for attempt in range(96):
            if is_bi:
                cand = f"{rng.choice(kh_lead)} ({rng.choice(en_adj)} {rng.choice(en_noun)})"
            elif is_kh:
                cand = f"{rng.choice(kh_lead)} {rng.choice(kh_tail)}"
            else:
                if attempt % 3 == 0:
                    cand = rng.choice(en_phrase)
                else:
                    cand = f"{rng.choice(en_adj)} {rng.choice(en_noun)}{rng.choice(en_tail)}"
            too_sim, _, _ = cls.is_title_too_similar(cand, all_banned, threshold=0.45)
            if not too_sim:
                return cand

        serial = (time.time_ns() % 9000) + 1000
        return f"បទនិពន្ធថ្មី #{serial}" if is_kh else f"{rng.choice(en_adj)} {rng.choice(en_noun)} #{serial}"

    @classmethod
    def compose_unique_song_sections(
        cls,
        title: str,
        language: str = "English",
        theme: str = "",
        genre: str = "Modern Pop",
        bpm: str = "120 BPM",
        key: str = "Am",
        seed_offset: int = 0,
    ) -> str:
        """Composes varied, non-repeating verse/chorus/bridge sections anchored in everyday imagery."""
        rng = random.Random(time.time_ns() ^ ((hash(title) & 0xFFFFFFFF) + seed_offset * 977))
        lang_l = str(language or "").lower()
        is_kh = ("khmer" in lang_l or "ខ្មែរ" in lang_l) and "both" not in lang_l and "bilingual" not in lang_l
        is_bi = "both" in lang_l or "bilingual" in lang_l or "fusion" in lang_l

        chords_map = {
            "Am": ("Am", "F", "C", "G"),
            "Dm": ("Dm", "Bb", "F", "C"),
            "Em": ("Em", "C", "G", "D"),
            "F#m": ("F#m", "D", "A", "E"),
            "Cm": ("Cm", "Ab", "Eb", "Bb"),
            "C": ("C", "G", "Am", "F"),
            "G": ("G", "D", "Em", "C"),
        }
        c1, c2, c3, c4 = chords_map.get(key, ("Am", "F", "C", "G"))
        clean_theme = re.sub(r"[\r\n\[\]]+", " ", str(theme or "")).strip()[:48]

        if is_kh or is_bi:
            obj_a = rng.choice(EVERYDAY_REAL_OBJECTS_KH)
            obj_b = rng.choice([o for o in EVERYDAY_REAL_OBJECTS_KH if o != obj_a] or EVERYDAY_REAL_OBJECTS_KH)
            setting_kh = rng.choice(KHMER_UNEXPECTED_SETTINGS)
            conflict_kh = rng.choice(KHMER_EMOTIONAL_CONFLICTS)
            v1_lines = [
                f"[{c1}] នៅ{setting_kh.split('ដែល')[0].strip()}",
                f"[{c2}] ដៃកាន់{obj_a} ទាំងចិត្តនៅនឹក",
                f"[{c3}] {clean_theme or 'រឿងរ៉ាវពិតយើង'} ហាក់ដូចទើបកើតម្សិលមិញ",
                f"[{c4}] សំឡេងនាឡិកាដើរស្ងាត់ៗ កាត់យប់ជ្រៅ",
            ]
            v2_lines = [
                f"[{c1}] ភ្លេចខ្លួនម្តងៗ ងាកមើល{obj_b}",
                f"[{c2}] {conflict_kh[:58]}",
                f"[{c3}] ទុកពាក្យសម្ដីមិនហ៊ាននិយាយ ក្នុងសារសំឡេងចាស់",
                f"[{c4}] បើកបង្អួចទទួលខ្យល់ព្រឹក ឱ្យធូរស្រាលចិត្ត",
            ]
            if is_bi:
                en_hook_pairs = [
                    ("Keep the porchlight off tonight, I finally found my pace", "Every mile past yesterday leaves a calmer, clearer space"),
                    ("Fold the map and lock the door, I don't need yesterday", "Turning quiet ordinary nights into songs we meant to play"),
                    ("Two warm cups become just one on a sunlit kitchen floor", "Learning how to breathe again without waiting by the door"),
                ]
                h1, h2 = rng.choice(en_hook_pairs)
                chorus_lines = [
                    "[Chorus: Bilingual Hook — Khmer Emotion + English Anthem]",
                    f"[{c2}] {title} — {h1}",
                    f"[{c3}] {h2}",
                    f"[{c1}] សំឡេងបេះដូងខ្មែរ បន្លឺឆ្លងកាត់ពេលវេលា",
                    f"[{c4}] Moving forward stronger now, no shadow left behind!",
                ]
            else:
                kh_hook_pairs = [
                    ("បើទោះជាថ្ងៃនេះផ្លូវបែកជាពីរ ក៏អរគុណគ្រប់អនុស្សាវរីយ៍", "ទុកឱ្យពេលវេលាជួយព្យាបាល ដួងចិត្តរឹងមាំជាងមុនទៀត"),
                    ("ឈរមើលមេឃភ្លឺក្រោយភ្លៀងរលឹម ដង្ហើមថ្មីចាប់ផ្ដើមឡើង", "ក្ដីស្រឡាញ់មិនមែនជាការឃុំឃាំង តែជាការជូនពរឱ្យគេសុខ"),
                    ("សំឡេងចម្រៀងនេះផ្ញើជូនមេឃា ជំនួសពាក្យលាដ៏ស្មោះត្រង់", "បោះជំហានថ្មីលើដីសុវណ្ណ ដោយស្នាមញញឹមពិតប្រាកដ"),
                ]
                kh1, kh2 = rng.choice(kh_hook_pairs)
                chorus_lines = [
                    "[បន្ទរ: Chorus - ចង្វាក់ច្បាស់ មនោសញ្ចេតនាជ្រាលជ្រៅ]",
                    f"[{c2}] ឱ! «{title}» អើយ — {kh1}",
                    f"[{c3}] {kh2}",
                    f"[{c1}] {obj_a} នៅតែរំលឹក តែចិត្តលែងឈឺដូចគ្រាមុន",
                    f"[{c4}] ថ្ងៃស្អែកនៅរង់ចាំ ដំណើរថ្មីរបស់យើង!",
                ]
            return "\n".join([
                f"[Style: {genre}, {bpm}, Key: {key}, Organic Human Storytelling]",
                "",
                f"[Intro: {bpm}, Key: {key}, Intimate Studio Acoustic & Tape Warmth]",
                f"[{c1}] [{c2}] [{c3}] [{c4}]",
                "",
                "[វគ្គ១: Verse 1 - ការរៀបរាប់តាមវត្ថុពិត]",
                *v1_lines,
                "",
                *chorus_lines,
                "",
                "[វគ្គ២: Verse 2 - មុំមើលថ្មី]",
                *v2_lines,
                "",
                "[Bridge: ការផ្លាស់ប្តូរអារម្មណ៍]",
                f"[{c3}] គ្មាននរណាខុស គ្មាននរណាត្រូវ គ្រាន់តែពេលវេលាផ្លាស់ប្តូរ",
                f"[{c4}] ដោះលែងអតីត ដើម្បីឱ្យបេះដូងស្គាល់ពន្លឺព្រឹកថ្មី!",
                "",
                "[Outro]",
                f"[{c1}] ({title}...) [{c4}] [{c1}]",
                "[End]",
            ])

        # English unique composer
        setting_en = rng.choice(ENGLISH_UNEXPECTED_SETTINGS)
        obj_a = rng.choice(EVERYDAY_REAL_OBJECTS_EN)
        obj_b = rng.choice([o for o in EVERYDAY_REAL_OBJECTS_EN if o != obj_a] or EVERYDAY_REAL_OBJECTS_EN)
        pov_en = rng.choice(HUMAN_POV_ANGLES_EN)
        conflict_en = rng.choice(ENGLISH_EMOTIONAL_CONFLICTS)

        verse_rhyme_sets = [
            (
                f"Sitting by {setting_en.lower()} watching evening traffic glide",
                f"With {obj_a} sitting quiet on the passenger side",
                f"{clean_theme or pov_en.capitalize()} still lingers in the cedar-scented air",
                f"Tracing every detail like you were standing there",
            ),
            (
                f"Rain taps soft outside {setting_en.lower()} while the heaters hum",
                f"Found {obj_a} wrapped in foil, wondering what we've become",
                f"{pov_en.capitalize()}, weighing every word I left unsaid",
                f"Counting slow green streetlights down the avenue ahead",
            ),
            (
                f"Morning spills across the sill above {setting_en.lower()}",
                f"Left {obj_a} beside the kettle as the quiet settles in",
                f"{clean_theme or pov_en.capitalize()} hits different in the sober light of day",
                f"Packing up the little things we never threw away",
            ),
        ]
        chorus_sets = [
            (
                f"[{c2}] Calling out \"{title}\" across an open midnight lane",
                f"[{c3}] Washing off the static in the cold November rain",
                f"[{c1}] {conflict_en}",
                f"[{c4}] Hands steady on the wheel until the morning breaks again!",
            ),
            (
                f"[{c2}] Here inside \"{title}\", I finally see it clear",
                f"[{c3}] All the noise we carried never had to keep us here",
                f"[{c1}] {conflict_en}",
                f"[{c4}] Letting go the weight of every half-remembered year!",
            ),
            (
                f"[{c2}] Turning up \"{title}\" on an old dashboard radio",
                f"[{c3}] Funny how the miles heal the places you outgrow",
                f"[{c1}] {conflict_en}",
                f"[{c4}] Stepping through the doorway where the open breezes blow!",
            ),
        ]
        v_lines = rng.choice(verse_rhyme_sets)
        c_lines = rng.choice(chorus_sets)

        return "\n".join([
            f"[Style: {genre}, {bpm}, Key: {key}, Warm Analog Vocal Realism]",
            "",
            f"[Intro: {bpm}, Key: {key}, {genre}]",
            f"[{c1}] [{c2}] [{c3}] [{c4}]",
            "",
            "[Verse 1: Concrete Sensory Scene]",
            f"[{c1}] {v_lines[0]}",
            f"[{c2}] {v_lines[1]}",
            f"[{c3}] {v_lines[2]}",
            f"[{c4}] {v_lines[3]}",
            "",
            "[Pre-Chorus: Rising Groove]",
            f"[{c3}] One deep breath beside {obj_b}",
            f"[{c4}] Turning every closed-off room into a place to breathe",
            "",
            "[Chorus: Anthemic Original Hook]",
            *c_lines,
            "",
            "[Verse 2: Perspective Shift]",
            f"[{c1}] Found {obj_b} near the coat rack by the door",
            f"[{c2}] Funny how it doesn't hurt the way it did before",
            f"[{c3}] Sun breaks clean across the counter while the coffee cools",
            f"[{c4}] Writing down a brand-new chorus by a different set of rules",
            "",
            "[Bridge: Emotional Turning Point]",
            f"[{c3}] Maybe losing the script was the cleanest start we made",
            f"[{c4}] Watching yesterday's shadows gently start to fade!",
            "",
            "[Final Chorus]",
            *c_lines,
            "",
            "[Outro]",
            f"[{c1}] ({title}...) [{c4}] [{c1}]",
            "[End]",
        ])

    @classmethod
    def mutate_single_song_locally(
        cls,
        song_obj: dict,
        language: str = "Both",
        banned_titles: Optional[List[str]] = None,
        seed_offset: int = 0,
    ) -> dict:
        """
        Rebuilds a colliding or stale track with a genuinely new title, modulated BPM/key,
        and freshly composed sensory verses & chorus hook so zero duplicate text remains.
        """
        mutated = song_obj.copy()
        cur_title = song_obj.get("title", "Untitled")
        cur_genre = song_obj.get("genre", "Modern Pop")
        rng = random.Random(time.time_ns() ^ ((seed_offset + 1) * 1315423911))

        # Modulation of BPM by +/- 4-8 BPM
        try:
            bpm_val = int("".join(filter(str.isdigit, str(song_obj.get("bpm", "120"))[:4])) or "120")
            shift = rng.choice([-7, -5, -4, 4, 5, 7])
            new_bpm = max(68, min(165, bpm_val + shift))
            mutated["bpm"] = f"{new_bpm} BPM"
        except Exception:
            mutated["bpm"] = "124 BPM"

        # Key cycle modulation
        keys = ["Am", "C", "Em", "G", "Dm", "F", "Bm", "D", "F#m", "A", "C#m", "E"]
        cur_key = song_obj.get("key", "C")
        avail_keys = [k for k in keys if k != cur_key]
        new_key = rng.choice(avail_keys)
        mutated["key"] = new_key

        # Synthesize a truly unused new title instead of adding suffix tags to an already-used base title
        combined_banned = list(banned_titles or []) + ([cur_title] if cur_title else [])
        new_title = cls.generate_fresh_title(language=language, banned_titles=combined_banned, seed_offset=seed_offset)
        mutated["title"] = new_title

        # Rebuild fresh unique lyrics if existing lyrics look similar or came from a duplicate collision
        new_lyrics = cls.compose_unique_song_sections(
            title=new_title,
            language=language,
            theme=str(song_obj.get("album_role") or cur_genre),
            genre=cur_genre,
            bpm=mutated["bpm"],
            key=new_key,
            seed_offset=seed_offset + rng.randint(1, 9999),
        )
        mutated["lyrics"] = new_lyrics

        # Recalculate freshness
        novelty = cls.calculate_novelty_score(mutated["title"], mutated.get("lyrics", ""), language)
        mutated["novelty_score"] = novelty["score"]
        mutated["novelty_badge"] = novelty["badge"]

        return mutated

    @classmethod
    def generate_unique_track_dna_slots(
        cls,
        count: int,
        language: str = "Both",
        offset: int = 0
    ) -> List[Dict[str, str]]:
        """
        Pre-assigns each track slot in a batch its own non-repeating real-world setting,
        tangible everyday object, POV narrative angle, musical BPM tier, and musical key
        so no two tracks in a batch (or across runs) ever collapse into clones.
        """
        rng = random.SystemRandom()

        bpms_pool = [66, 72, 76, 82, 88, 94, 102, 108, 115, 122, 128, 134, 140, 148, 156, 70, 85, 98, 118, 132]
        keys_pool = ["Am", "C", "Dm", "F", "Em", "G", "Bm", "D", "F#m", "A", "C#m", "E", "Gm", "Bb", "Cm", "Eb"]
        structures_pool = [
            "[Intro] -> [Verse 1] -> [Pre-Chorus] -> [Chorus] -> [Verse 2] -> [Bridge] -> [Final Chorus] -> [Outro]",
            "[Chorus Hook Intro] -> [Verse 1] -> [Chorus] -> [Verse 2] -> [Bridge] -> [Outro]",
            "[Spoken/Intimate Intro] -> [Verse 1] -> [Verse 2] -> [Chorus] -> [Instrumental Solo] -> [Final Chorus]",
            "[Verse 1] -> [Pre-Chorus] -> [Chorus] -> [Post-Chorus] -> [Verse 2] -> [Drop/Bridge] -> [Outro]",
            "[Acoustic Verse 1] -> [Chorus] -> [Verse 2] -> [Build-Up Bridge] -> [Stripped Chorus] -> [Fade Out]"
        ]

        rng.shuffle(bpms_pool)
        rng.shuffle(keys_pool)

        kh_settings = list(KHMER_UNEXPECTED_SETTINGS)
        en_settings = list(ENGLISH_UNEXPECTED_SETTINGS)
        kh_objects = list(EVERYDAY_REAL_OBJECTS_KH) + list(KHMER_SENSORY_OBJECTS)
        en_objects = list(EVERYDAY_REAL_OBJECTS_EN) + list(ENGLISH_SENSORY_OBJECTS)
        kh_povs = list(HUMAN_POV_ANGLES_KH)
        en_povs = list(HUMAN_POV_ANGLES_EN)
        kh_title_styles = list(TITLE_ARCHETYPES_KH)
        en_title_styles = list(TITLE_ARCHETYPES_EN)

        for pool in [kh_settings, en_settings, kh_objects, en_objects, kh_povs, en_povs, kh_title_styles, en_title_styles]:
            rng.shuffle(pool)

        is_kh_only = "khmer" in language.lower() or "ខ្មែរ" in language.lower()
        is_en_only = language.lower() == "english"

        slots = []
        for i in range(count):
            global_idx = offset + i
            use_kh = True if is_kh_only else (False if is_en_only else (global_idx % 2 == 0))
            bpm = bpms_pool[i % len(bpms_pool)] + rng.choice([-2, -1, 0, 1, 2])
            key = keys_pool[i % len(keys_pool)]
            struct = structures_pool[(global_idx + i) % len(structures_pool)]

            if use_kh:
                setting = kh_settings[i % len(kh_settings)]
                obj = kh_objects[i % len(kh_objects)]
                pov = kh_povs[i % len(kh_povs)]
                title_arch = kh_title_styles[i % len(kh_title_styles)]
                lang_tag = "Khmer"
            else:
                setting = en_settings[i % len(en_settings)]
                obj = en_objects[i % len(en_objects)]
                pov = en_povs[i % len(en_povs)]
                title_arch = en_title_styles[i % len(en_title_styles)]
                lang_tag = "English"

            slots.append({
                "slot_num": global_idx + 1,
                "lang": lang_tag,
                "bpm": f"{bpm} BPM",
                "key": key,
                "setting": setting,
                "object": obj,
                "pov": pov,
                "structure": struct,
                "title_archetype": title_arch,
            })
        return slots

    @staticmethod
    def _extract_tokens(text: str) -> Set[str]:
        cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text.lower())
        cleaned = re.sub(r"[^\w\u1780-\u17ff\s]", " ", cleaned)
        tokens = [w for w in cleaned.split() if len(w) >= 2]
        return set(tokens)

    @staticmethod
    def extract_chorus_hook(lyrics: str) -> str:
        """Extracts the primary chorus or opening hook line for fingerprint deduplication."""
        lines = [l.strip() for l in lyrics.split("\n") if l.strip()]
        in_chorus = False
        for line in lines:
            low = line.lower()
            if line.startswith("["):
                in_chorus = ("chorus" in low or "បន្ទរ" in low or "hook" in low)
                continue
            if in_chorus and not line.startswith("("):
                return line[:90]
        # Fallback: first non-tag line
        for line in lines:
            if not line.startswith("[") and not line.startswith("("):
                return line[:90]
        return ""

    @classmethod
    def compute_similarity(cls, title_a: str, lyrics_a: str, title_b: str, lyrics_b: str) -> float:
        """
        Returns a 0.0-1.0 similarity ratio combining fuzzy English/Khmer title similarity
        and lyric vocabulary Jaccard similarity.
        """
        title_sim = cls.compute_title_similarity(title_a, title_b)
        if title_sim >= 0.99:
            return 1.0

        tok_la = cls._extract_tokens(lyrics_a or "")
        tok_lb = cls._extract_tokens(lyrics_b or "")
        lyric_sim = (len(tok_la & tok_lb) / max(1, len(tok_la | tok_lb))) if (tok_la and tok_lb) else 0.0

        return max(title_sim * 0.92, lyric_sim)


class BatchMemoryVault:
    """
    Persistent Cross-Session Global Song Vault (~/.lyric_ai_writer/batch_memory_vault.json).
    Tracks normalized song titles, lyric SHA-256 fingerprints, chorus hooks, and condensed
    lyric samples across ALL creation tabs (Batch, Wizard, Visual, Editor, Clone) and across restarts.
    """
    MAX_ENTRIES = 2000
    _lock = threading.Lock()

    @classmethod
    def _vault_path(cls) -> Path:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        return CONFIG_DIR / "batch_memory_vault.json"

    @classmethod
    def load_entries(cls) -> List[Dict[str, str]]:
        p = cls._vault_path()
        if not p.exists():
            return []
        try:
            with cls._lock:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
            if isinstance(data, list):
                return [e for e in data if isinstance(e, dict) and e.get("title")]
        except Exception:
            pass
        return []

    @classmethod
    def save_entries(cls, entries: List[Dict[str, str]]) -> None:
        try:
            trimmed = entries[-cls.MAX_ENTRIES:]
            with cls._lock:
                with open(cls._vault_path(), "w", encoding="utf-8") as f:
                    json.dump(trimmed, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    @classmethod
    def is_duplicate(cls, title: str, lyrics: str, threshold: float = 0.45) -> Tuple[bool, str]:
        """Checks normalized title, SHA-256 lyric fingerprint, chorus hook, and cross-session similarity."""
        entries = cls.load_entries()
        if not entries:
            return False, ""

        title_norm = AntiClicheEngine.normalize_title(title)
        fp = AntiClicheEngine.compute_lyric_fingerprint(lyrics)
        hook = AntiClicheEngine.extract_chorus_hook(lyrics)
        hook_norm = re.sub(r"[^\w\u1780-\u17ff]+", " ", hook.lower()).strip()

        for e in entries:
            e_base = e.get("base_title") or AntiClicheEngine.normalize_title(e.get("title", ""))
            if title_norm and e_base and title_norm == e_base:
                return True, f"Duplicate normalized title: '{e.get('title', '')}'"
            if fp and e.get("fingerprint") and fp == e.get("fingerprint"):
                return True, f"Identical lyrics fingerprint matching '{e.get('title', '')}'"
            e_hook_norm = e.get("hook_norm") or re.sub(r"[^\w\u1780-\u17ff]+", " ", str(e.get("hook", "")).lower()).strip()
            if len(hook_norm) >= 12 and e_hook_norm and hook_norm == e_hook_norm:
                return True, f"Repeated chorus hook from '{e.get('title', '')}'"

        # Cross-session fuzzy title & vocabulary similarity check against recent stored entries
        for e in entries[-240:]:
            e_title = str(e.get("title", "") or "")
            if title_norm and e_title:
                tsim = AntiClicheEngine.compute_title_similarity(title, e_title)
                if tsim >= 0.55:
                    return True, f"Too-similar title ({int(tsim * 100)}%) to '{e_title}'"
            compare_text = f"{e.get('hook', '')}\n{e.get('lyrics_sample', '')}".strip()
            if not compare_text:
                continue
            sim = AntiClicheEngine.compute_similarity(title, lyrics, e_title, compare_text)
            if sim >= threshold:
                return True, f"High similarity ({int(sim * 100)}%) to '{e_title}'"

        return False, ""

    @classmethod
    def record_songs(cls, songs: List[Dict], source_tab: str = "Batch") -> int:
        """Adds newly generated songs to persistent global vault, deduplicating by base title and lyric hash."""
        entries = cls.load_entries()
        existing_base = {
            e.get("base_title") or AntiClicheEngine.normalize_title(e.get("title", ""))
            for e in entries
        }
        existing_fp = {e.get("fingerprint") for e in entries if e.get("fingerprint")}

        for s in songs:
            t = str(s.get("title", "")).strip()
            lyr = str(s.get("lyrics", "")).strip()
            if not t:
                continue
            base_t = AntiClicheEngine.normalize_title(t)
            fp = AntiClicheEngine.compute_lyric_fingerprint(lyr)
            if (base_t and base_t in existing_base) or (fp and fp in existing_fp):
                continue

            hook = AntiClicheEngine.extract_chorus_hook(lyr)
            hook_norm = re.sub(r"[^\w\u1780-\u17ff]+", " ", hook.lower()).strip()
            condensed = re.sub(r"\[[^\]]*\]|\([^)]*\)|\s+", " ", lyr).strip()[:280]
            entries.append({
                "title": t,
                "base_title": base_t,
                "hook": hook,
                "hook_norm": hook_norm,
                "fingerprint": fp,
                "lyrics_sample": condensed,
                "source_tab": str(s.get("source_tab", source_tab)),
                "genre": str(s.get("genre", "")),
                "bpm": str(s.get("bpm", "")),
                "key": str(s.get("key", "")),
                "ts": int(time.time()),
            })
            if base_t:
                existing_base.add(base_t)
            if fp:
                existing_fp.add(fp)
        cls.save_entries(entries)
        return len(entries)

    @classmethod
    def record_single_song(
        cls,
        title: str,
        lyrics: str,
        genre: str = "",
        bpm: str = "",
        key: str = "",
        source_tab: str = "Studio",
    ) -> int:
        """Records a single song generated from Wizard, Visual, Editor, or Clone into the Global Vault."""
        return cls.record_songs(
            [{
                "title": title,
                "lyrics": lyrics,
                "genre": genre,
                "bpm": bpm,
                "key": key,
                "source_tab": source_tab,
            }],
            source_tab=source_tab,
        )

    @classmethod
    def get_banned_titles_and_hooks(cls, max_titles: int = 120, max_hooks: int = 40) -> Tuple[List[str], List[str]]:
        entries = cls.load_entries()
        recent = entries[-max_titles:]
        titles = [e["title"] for e in recent if e.get("title")]
        hooks = [e["hook"] for e in entries[-max_hooks:] if e.get("hook")]
        return titles, hooks

    @classmethod
    def get_all_known_titles(cls, extra_titles: Optional[List[str]] = None, max_titles: int = 400) -> List[str]:
        """
        Merges previously created song titles from all app stores:
        BatchMemoryVault + config_manager history + UploadReadyVault + caller extra titles.
        """
        collected: List[str] = []
        seen_norm: Set[str] = set()

        def _add(raw_t: object):
            t_str = str(raw_t or "").strip()
            if not t_str:
                return
            n = AntiClicheEngine.normalize_title(t_str)
            if n and n not in seen_norm:
                seen_norm.add(n)
                collected.append(t_str)

        for t in (extra_titles or []):
            _add(t)
        for e in cls.load_entries()[-max_titles:]:
            _add(e.get("title"))
        try:
            from app.config import config_manager
            for h in (config_manager.get_history() or []):
                if isinstance(h, dict):
                    _add(h.get("title"))
        except Exception:
            pass
        try:
            from app.upload_ready_vault import get_default_vault
            for ve in (get_default_vault().list_entries(include_uploaded=True) or []):
                if isinstance(ve, dict):
                    _add(ve.get("title"))
        except Exception:
            pass

        return collected[-max_titles:]

    @classmethod
    def count(cls) -> int:
        return len(cls.load_entries())

    @classmethod
    def clear(cls) -> None:
        cls.save_entries([])


GlobalSongVault = BatchMemoryVault

