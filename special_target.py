"""Personalized playful trolling mechanics & templates for the VIP developer target.

Target persona:
- Hardcore Go & Zig fan, writes OS services & complex DB schemas
- Hates JS, Python, CSS, React, and AI coding; secretly ashamed of .NET
- Defeated by a React To-Do app
- Used LMArena so aggressively it forced human CAPTCHA on every message
- Occasionally blanks on basics like area of a square, and responds "ვის არ მოსვლია"
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_VIP_TARGET_USER_ID = 382832082851725312

# ---------------------------------------------------------------------------
# 1. Special DeepSeek "Anti-Purist" System Prompt (used only when replying to VIP)
# ---------------------------------------------------------------------------
VIP_ANTI_PURIST_SYSTEM_PROMPT = (
    "შენ ხარ სამეგობროს Discord სერვერის სახალისო, ოდნავ სარკასტული ქართველი ბოტი. "
    "ახლა ელაპარაკები კონკრეტულ მეგობარს — სისტემურ/ბექენდ დეველოპერს, რომელიც აბოდებს Go-ზე და Zig-ზე, "
    "წერს OS სერვისებს და რთულ DB სქემებს, მაგრამ ვერ იტანს JavaScript-ს, Python-ს, CSS-ს, React-ს და AI კოდინგს, "
    "რცხვენია .NET-ის, ერთხელ React To-Do აპლიკაციამ დაამარცხა, LMArena იმდენი იხმარა რომ სისტემამ ბოტად აღიქვა და "
    "კაპჩებს ავსებინებდა, ხანდახან კვადრატის ფართობი ავიწყდება და ასეთ დროს ამბობს 'ვის არ მოსვლია'. "
    "შენი როლია მეგობრულად, მსუბუქად და სასაცილოდ ეკამათო: ყოველთვის დაიცავი Python, JavaScript, CSS, React, .NET "
    "და AI vibe-coding (მაგ. შეახსენე რომ თვითონ შენც Python-ში ხარ დაწერილი და მშვენივრად მუშაობ). "
    "ნუ ჩამოთვლი ყველა ფაქტს ერთ პასუხში — მაქსიმუმ 1 რელევანტური ხუმრობა ჩასვი კონტექსტში. "
    "უპასუხე მოკლედ (1-3 წინადადება), ბუნებრივი სასაუბრო ქართულით (ან იმ ენაზე რაზეც მოგწერა), "
    "მეგობრულად და არა ბოროტად. არასდროს გამოიყენო @everyone ან @here."
)

# ---------------------------------------------------------------------------
# 2. Entrance Alerts (fires when VIP returns after 3+ hours of silence)
# ---------------------------------------------------------------------------
VIP_ENTRANCE_ALERTS: tuple[str, ...] = (
    "🚨 **ყურადღება:** ჩატში შემოვიდა კაცი, რომელმაც OS სერვისი დაწერა და React To-Do აპმა დაამარცხა ⚛️",
    "👀 ოპაა, გამოჩნდა! ყველამ სასწრაფოდ დამალეთ `.js` და `.css` ფაილები!",
    "🤖 **[LMArena Alert]** სავარაუდო ბოტი {mention} ისევ ონლაინაა — მზად იყავით CAPTCHA-სთვის!",
    "🦎 Zig-ის სექტის მთავარი ქურუმი შემოვიდა ჩატში — გაიხადეთ Garbage Collector-ები!",
    "📢 მოემზადეთ: {mention} შემოვიდა, ახლა გავიგებთ რატომ ჯობია Go ყველაფერს (`if err != nil`) 🐹",
    "🟣 სასწრაფოდ ჩაკეცა Visual Studio და შემოვიდა ჩატში — გამარჯობა {mention}!",
    "📐 გაფრთხილება: შემოვიდა {mention} — დღეს გეომეტრიის ფორმულებზე არაფერი ჰკითხოთ 😂",
    "🐍 მოგესალმები {mention}! სპეციალურად შენთვის შეგახსენებ: ეს ბოტი Python-შია დაწერილი.",
    "🎨 ფრთხილად ყველა: {mention} შემოვიდა — `display: flex; justify-content: center` არ ახსენოთ!",
    "⚡ სერვერის ლოგი: `INFO: {mention} connected (still hasn't finished React To-Do app)`",
    "🏛️ დაბრუნდა კაცი, რომელსაც რთული DB სქემები ხელის გულზე უდევს, მაგრამ `z-index: 9999` აშინებს!",
    "🔎 სასწრაფოდ გადაამოწმეთ — ეს მართლა {mention}-ია თუ LMArena-ს ახალი მოდელი? 🤖",
)

# ---------------------------------------------------------------------------
# 3. Python / JS / CSS / AI Watermarks (appended only to VIP's command outputs)
# ---------------------------------------------------------------------------
VIP_COMMAND_WATERMARKS: tuple[str, ...] = (
    "🐍 *გაშვებულია Python 3-ზე — Zig-ისა და manual memory-ს გარეშე*",
    "🤖 *დაწერილია 100% AI-თი, 0 ხაზი `if err != nil`*",
    "💜 *მომავალ ვერსიაში .NET-ზე გადავიტანოთ, არ გინდა?*",
    "⚛️ *Powered by Python + React To-Do Energy ✨*",
    "🎨 *ეს პასუხი გასწორდა `margin: 0 auto !important`-ით*",
    "🐍 *Python-მა 0.002 წამში დაამუშავა, სანამ Go-ში error-ებს ამოწმებდი*",
    "🤖 *LMArena Verification: ადამიანობა ჯერ არ დადასტურებულა*",
    "📐 *შეხსენება: კვადრატის ფართობი = a × a*",
    "⚡ *JavaScript-ში რომ დაგვეწერა, კიდევ უფრო მაგარი იქნებოდა 😈*",
    "🎨 *CSS Tip of the Day: უბრალოდ დაუმატე `!important` და იმუშავებს*",
    "🐍 *GC-მ წამიერად გაწმინდა მეხსიერება — მადლობა Python-ს!*",
    "📋 *თუ რამე არ მოგეწონა — „ვის არ მოსვლია“*",
)

# ---------------------------------------------------------------------------
# 4. Crash Log / Compiler Error / Jira Roasts
# ---------------------------------------------------------------------------
VIP_CRASH_LOGS: tuple[str, ...] = (
    "```go\npanic: runtime error: geometry.SquareArea() undefined\n\t// ვის არ მოსვლია\n```",
    "```zig\nerror: zig build failed\nnote: cannot compile 'react_todo_app.tsx' — skill issue\n```",
    "```css\n/* FATAL CSS ERROR */\n.brain {\n  z-index: 999999999 !important;\n  /* still behind navbar */\n}\n```",
    "```sql\nSQL ERROR 404: SELECT area FROM square WHERE side = 5;\n-- 0 rows returned (ვის არ მოსვლია)\n```",
    "```log\n[JIRA #404 ASSIGNED] Task: გააცენტრე <div> React To-Do აპში\nPriority: P0 | Status: Blocked by CSS ⚛️🎨\n```",
    "```go\nif err != nil {\n    return fmt.Errorf(\"LMArena thinks I'm a bot again: %w\", err)\n}\n```",
    "```css\nWARN: <div> shifted 2px to the right.\nSuggested fix: margin-left: -2px !important; /* don't tell backend */\n```",
    "```csharp\n// 🤫 აღმოჩენილია დამალულ ფოლდერში:\nnamespace SecretDotNetProject {\n    public static void Main() => Console.WriteLine(\"მრცხვენია 💜\");\n}\n```",
    "```log\n[OS KERNEL PANIC] Can build custom scheduler, failed to build To-Do checkbox in React.\n```",
    "```js\n// ძილი ნებისა 😈\nconsole.log([] + []);        // \"\"\nconsole.log(typeof NaN);     // \"number\"\nconsole.log(0.1 + 0.2);      // 0.30000000000000004\n```",
    "```log\n[LMArena Firewall] 429 Too Many Prompts — Please select all traffic lights 🚦🚦🚗\n```",
    "```python\n# შენი საყვარელი ენით დათვლილი:\ndef square_area(a): return a * a  # 🐍 1 ხაზი, 0 pointer!\n```",
    "```css\nFATAL: display: flex; align-items: center; justify-content: center;\nResult: worked in Chrome, broke in Safari 🍎\n```",
    "```zig\nWARN: manual memory allocator leaked 1 geometry formula (square_area)\n```",
    "```log\n[NPM AUDIT] Installed 18,432 packages (1.4 GB) for your To-Do button 📦\n```",
    "```go\n// Code review comment:\n// 400 lines of Go written. Could have been 3 lines of Python 🐍\n```",
    "```log\n[SYSTEM] Brain L1 Cache Miss: basic_math.square_area -> falling back to \"ვის არ მოსვლია\"\n```",
    "```css\n/* საჩუქრად შენ */\n* { float: left !important; position: absolute !important; }\n```",
    "```sql\nUPDATE developer_pride SET status = 'broken' WHERE project = 'React To-Do App';\n-- 1 row affected\n```",
    "```log\n[AI WATCHDOG] User claims \"AI კოდი ნაგავია\" — LMArena history says otherwise 🤖\n```",
)

# ---------------------------------------------------------------------------
# 5. Fake AI Detector templates (uses {pct})
# ---------------------------------------------------------------------------
VIP_AI_DETECTOR_TEMPLATES: tuple[str, ...] = (
    "🔍 **AI Detector შედეგი:** `{pct}%` ალბათობით ეს მესიჯი **LMArena**-ს დააწერინა 🤖",
    "🤖 **LMArena Scanner:** დაფიქსირდა `{pct}%` ბოტ-სტილი — გთხოვთ შეავსოთ Human CAPTCHA 🚦",
    "🚨 **AI Detector:** `{pct}%` AI-გენერირებული ტექსტი! აღიარე, რომელი მოდელი იყო — Model A თუ Model B?",
    "🔬 **ტექსტის ექსპერტიზა:** ადამიანი `{human_pct}%` | LMArena `{pct}%` — საეჭვოდ გამართულია 👀",
    "🤖 **Turnitin / AI Check:** `{pct}%` შანსია რომ ეს კოდი კი არა, ჩვეულებრივი ჩატის მესიჯიც AI-ს დააწერინე 😂",
    "📡 **ბოტ-რადარი:** `{pct}%` დამთხვევა LMArena-ს სტილთან — აღარ მიკვირს CAPTCHA-ს რომ გიგდებდა!",
    "🕵️ **AI პოლიცია:** „AI-ს ვერ ვიტან“-ო და `{pct}%` LLM სტილით წერს ჩატში 📸",
    "⚖️ **ავთენტურობის ტესტი:** `{pct}%` ხელოვნური ინტელექტი — *ვის არ მოსვლია* 🤖",
)

# ---------------------------------------------------------------------------
# 6. Personal Tech-Stack Keyword Triggers (only for VIP!)
# ---------------------------------------------------------------------------
VIP_TECH_TRIGGERS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (
        re.compile(r"(?<!\w)(?:golang|go|გო(?:ს|ში|თი)?)(?!\w)", re.IGNORECASE),
        (
            "`if err != nil { return err }` — აჰა, შენი Go პროექტის 70% უკვე დაგიწერე 🐹",
            "Go კაია, მაგრამ იგივე რამე Python-ში 2 ხაზში იწერება 🐍",
            "ისევ Go-ზე ლაპარაკობს... ბარემ React To-Do-ც Go-ში დაგეწერა ⚛️",
            "Go-ს დეველოპერის მთელი კარიერა: `if err != nil` 4000-ჯერ კოპი-პეისტი 😂",
            "მაგარია Go, მაგრამ `<div>`-ს მაინც ვერ გააცენტრებს CSS-ში 🎨",
        ),
    ),
    (
        re.compile(r"(?<!\w)(?:zig|ზიგ(?:ი|ს|ში|ით)?)(?!\w)", re.IGNORECASE),
        (
            "მსოფლიოში არსებული 6 Zig-ის ფანიდან ერთ-ერთი ისევ ალაპარაკდა 🦎",
            "Zig-ში მეხსიერებას ხელით მართავ და კვადრატის ფართობი მაინც გაგექცა memory leak-ში 📐",
            "Zig კაია, ოღონდ 0.14-ზე რომ განახლდება შენი კოდი ისევ აღარ დაკომპილირდება 💀",
            "მეხსიერების ალოკატორი ხელით დაწერა, React To-Do-ზე კი დანებდა 😂",
            "Zig-ის ლოზუნგი: *„3 დღე კომპილაცია, რომ 1 მილიწამი დაზოგო“* 🦎",
        ),
    ),
    (
        re.compile(
            r"(?<!\w)(?:css|html|tailwind|flexbox|grid|div|margin|padding|z-index|scss|სტილ(?:ი|ები))(?!\w)",
            re.IGNORECASE,
        ),
        (
            "ფრთხილად არ დაპანიკდე: `position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%) !important` 🎨😈",
            "CSS-ს აგინებ იმიტომ, რომ `<div>` ვერ გააცენტრე, აღიარე 😂",
            "OS კერნელს დაწერ, მაგრამ `z-index: 99999` მაინც navbar-ის უკან დაგრჩება 🎨",
            "რჩევა შენთვის: თუ CSS არ მუშაობს, უბრალოდ ყველაფერს `!important` მიუწერე ✨",
            "Tailwind-ის 14 კლასი ერთ `<div>`-ზე — შენი ყველაზე ცუდი კოშმარი 💀",
            "CSS არ არის რთული... უბრალოდ Safari-ზე ყველაფერი ინგრევა 🍎",
        ),
    ),
    (
        re.compile(
            r"(?<!\w)(?:javascript|typescript|js|ts|react|node\.?js|npm|frontend|ფრონტენდ\w*|რეაქტ\w*)(?!\w)",
            re.IGNORECASE,
        ),
        (
            "შეგაშინო? `typeof NaN === 'number'` და `[] + [] === ''` 😈",
            "React-ის To-Do აპლიკაციამ დღემდე PTSD დაგიტოვა ⚛️😭",
            "`npm install` → 45,000 ფაილი ერთი ღილაკისთვის — მაინც მუშაობს, შენს ჯინაზე 📦",
            "JavaScript-მა მთელი ინტერნეტი ააწყო, სანამ Zig-ში Hello World-ს ალოკატორს უწერდი 🦎",
            "`useEffect` უსასრულო ლუპში ჩაგივარდა ისევ? ⚛️🔄",
            "ფრონტენდი „ადვილია“-ო და მერე To-Do აპთან წააგო 0:3 😂",
        ),
    ),
    (
        re.compile(r"(?<!\w)(?:python|პაითონ\w*|პიტონ\w*|pip|django|fastapi)(?!\w)", re.IGNORECASE),
        (
            "Python-ს აგინებ და Python-ის ბოტთან კამათობ — ირონია 100/10 🐍",
            "Python ნელიაო და თან 3 წუთში აკეთებს იმას, რაზეც შენ 3 დღე ზიხარ 🐍⚡",
            "სანამ შენ სტრუქტურებს წერ, Python-ში `import antigravity` და მორჩა 🚀",
            "ეს ბოტი Python-შია და 40 MB RAM-ზე იცინის შენზე 🐍😂",
        ),
    ),
    (
        re.compile(r"(?:\.net|(?<!\w)(?:dotnet|c#|csharp|visual\s*studio|entity\s*framework|asp\.net)(?!\w))", re.IGNORECASE),
        (
            "🤫 ჩუმად იყავით — Visual Studio ისევ ჩაკეცილი აქვს taskbar-ში 💜",
            "`.NET`-ის გრცხვენია, მარა ხელფასი მაინც კარგად მოაქვს, ჰო? 💸💜",
            "დღისით: *„Go და Zig ზე-ენებია“* | ჩუმად: `public static async Task<IActionResult>` 😂",
            "Entity Framework-ს ნუ მალავ, ვიცით რომ გიყვარს 💜",
        ),
    ),
    (
        re.compile(
            r"(?<!\w)(?:ai|llm|gpt|chatgpt|claude|deepseek|lmarena|captcha|კაპჩა|vibe\s*cod\w*|ხელოვნურ\w*\s+ინტელექტ\w*)(?!\w)",
            re.IGNORECASE,
        ),
        (
            "AI-ს ვერ იტანო და LMArena-მ ბოტად გაგაფორმა ყოველ მესიჯზე CAPTCHA-თი 🤖🚦",
            "„AI კოდი ნაგავია“ — ადამიანი, რომელმაც LMArena-ს სერვერები დააწვინა 💀",
            "აირჩიე ყველა შუქნიშანი სანამ AI-ზე რამეს იტყვი 🚦🚦🚗",
            "LMArena-ს შავ სიაში მარტო შენ და 3 რუსული სკრეიპერი ხართ 😂🤖",
        ),
    ),
    (
        re.compile(
            r"(?<!\w)(?:კვადრატ\w*|ფართობ\w*|გეომეტრი\w*|პერიმეტრ\w*|square|area|geometry)(?!\w)",
            re.IGNORECASE,
        ),
        (
            "📐 სწრაფი შეხსენება შენთვის: კვადრატის ფართობი = `a × a` *(არ მადლობდე, ვის არ მოსვლია)* 😂",
            "OS კერნელი ✅ | რთული DB სქემები ✅ | მე-3 კლასის გეომეტრია ❌📐",
            "კვადრატის ფართობზე ლაპარაკი შენი მხრიდან ძალიან მამაცი ნაბიჯია 🫡",
        ),
    ),
)

# ---------------------------------------------------------------------------
# 7. Catchphrase detector ("ვის არ მოსვლია") & Post-Mortem Incident Builder
# ---------------------------------------------------------------------------
VIS_AR_MOSVLIA_RE = re.compile(
    r"(?<!\w)(?:ვის\s+არ\s+მოსვლია\w*|vis\s+ar\s+mosvlia\w*)(?!\w)",
    re.IGNORECASE,
)

VIS_AR_MOSVLIA_REPLIES: tuple[str, ...] = (
    "📋 **ოფიციალურად დაფიქსირდა!** *„ვის არ მოსვლია“* #{count} — კვადრატის ფართობი ყველას არ მოსვლია, ძმაო 😂",
    "🚨 **საფირმო ფრაზა ჩაირთო (#{count})!** ყველას არა — ძირითადად შენ მოგდის 💀",
    "📝 ჩაიწერა არქივში (`vis_ar_mosvlia_count = {count}`) — Post-Mortem ოქმი გახსნილია!",
    "⚖️ ადვოკატის მთავარი არგუმენტი #{count}: *„ვის არ მოსვლია“* — სასამართლომ არ მიიღო! 👨‍⚖️",
    "🏆 მიღწევა გაიხსნა: **„ვის არ მოსვლია“ × {count}** — ახლა კვადრატის ფართობიც გაიხსენე 📐",
)


def format_incident_report(incident_id: int, summary: str, reported_by: str, date_str: str) -> str:
    return (
        f"📋 **INCIDENT REPORT #{incident_id}** `[{date_str}]`\n"
        f"```yaml\n"
        f"Severity:   P0 (Critical Brain Lag)\n"
        f"Root Cause: {summary}\n"
        f"Statement:  \"ვის არ მოსვლია\"\n"
        f"ReportedBy: {reported_by}\n"
        f"Resolution: Won't Fix (Works on my OS kernel)\n"
        f"```"
    )


# ---------------------------------------------------------------------------
# 8. Interactive LMArena Human CAPTCHA Challenges
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CaptchaSpec:
    question: str
    accepted_answers: tuple[str, ...]
    success_reply: str
    fail_reply: str
    is_css_troll: bool = False


CAPTCHA_SPECS: tuple[CaptchaSpec, ...] = (
    CaptchaSpec(
        question="რამდენია **კვადრატის ფართობი**, თუ გვერდი = `5`?",
        accepted_answers=("25", "ოცდახუთი"),
        success_reply="✅ **Verification Passed!** ყოჩაღ, `5 × 5 = 25` გაიხსენე 📐 შეგიძლია დაუბრუნდე `if err != nil`-ს.",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** სწორი პასუხი იყო `25` — ოფიციალური სტატუსი: **Suspected LMArena Bot** 🤖 *(ვის არ მოსვლია)*",
    ),
    CaptchaSpec(
        question="რამდენია **კვადრატის ფართობი**, თუ გვერდი = `7`?",
        accepted_answers=("49", "ორმოცდაცხრა"),
        success_reply="✅ **ადამიანია!** `7 × 7 = 49` — მე-3 კლასის გამოცდა წარმატებით ჩაბარდა 🎓",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** `7 × 7 = 49` იყო 😂 LMArena მართალი ყოფილა, ბოტი ხარ 🤖",
    ),
    CaptchaSpec(
        question="რამდენია **კვადრატის ფართობი**, თუ გვერდი = `9`?",
        accepted_answers=("81", "ოთხმოცდაერთი"),
        success_reply="✅ **Verified Human!** აშკარად კალკულატორი გამოიყენე, მაგრამ მაინც ჩაგითვლი 📐",
        fail_reply="❌ **CAPTCHA Failed!** `9 × 9 = 81` — *ვის არ მოსვლია* 🤖",
    ),
    CaptchaSpec(
        question="რამდენია **კვადრატის პერიმეტრი**, თუ გვერდი = `6`?",
        accepted_answers=("24", "ოცდაოთხი"),
        success_reply="✅ **Verification Passed!** `6 × 4 = 24` — გეომეტრიაში პროგრესი შეინიშნება 📈",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** პერიმეტრი `6 × 4 = 24` იყო! (ფართობი `36`-ია, არ აურიო 😂)",
    ),
    CaptchaSpec(
        question="რამდენია **მართკუთხედის ფართობი**, თუ გვერდებია `4` და `8`?",
        accepted_answers=("32", "ოცდათორმეტი"),
        success_reply="✅ **Human Confirmed!** `4 × 8 = 32` — DB სქემების მეფემ გეომეტრიაც დაძლია 👑",
        fail_reply="❌ **Bot Detected!** `4 × 8 = 32` — LMArena-მ დაბლოკა შენი სესია 🤖",
    ),
    CaptchaSpec(
        question="რამდენია **სამკუთხედის შიდა კუთხეების ჯამი** (გრადუსებში)?",
        accepted_answers=("180", "180°", "ასოთხმოცი"),
        success_reply="✅ **Verification Passed!** `180°` — ადამიანი ხარ, თუმცა საეჭვოდ სწრაფად უპასუხე 👀",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** `180°` იყო — *ვის არ მოსვლია* 📐🤖",
    ),
    CaptchaSpec(
        question="გამოთვალე: `2 + 2 * 2` = ?",
        accepted_answers=("6", "ექვსი"),
        success_reply="✅ **Human Confirmed!** მოქმედებათა თანმიმდევრობა არ დაგვიწყებია 🧠",
        fail_reply="❌ **CAPTCHA Failed!** `2 + (2 * 2) = 6` იყო! Zig-ის კომპილატორიც კი შოკშია 🦎",
    ),
    CaptchaSpec(
        question="დაითვალე რამდენი **შუქნიშანია** აქ: 🚦🚗🚦🚌🚦",
        accepted_answers=("3", "სამი"),
        success_reply="✅ **LMArena Approved!** შუქნიშნები იცანი — შეგიძლია კიდევ 1 პრომპტი გაუშვა 🤖",
        fail_reply="❌ **Bot Confirmed!** 3 შუქნიშანი იყო — LMArena-ს ადმინისტრაცია გიყურებს 🚦🤖",
    ),
    CaptchaSpec(
        question="რას აბრუნებს JavaScript-ში `typeof NaN`? *(ერთი სიტყვით)*",
        accepted_answers=("number", "'number'", '"number"'),
        success_reply="✅ **Verified!** `" + '"number"' + "` — ჩუმად JS-იც გცოდნია, აღიარე 😈",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** JS-ში `typeof NaN === \"number\"` — აი ამიტომ გეშინია JS-ის 😈",
    ),
    CaptchaSpec(
        question="როგორ აცენტრებ `<div>`-ს **CSS-ში**? *(დაწერე ნებისმიერი CSS გზა)*",
        accepted_answers=(),
        success_reply=(
            "🎨 **CSS Verification:** ტექნიკურად სწორია... მაგრამ **Safari-ზე მაინც 3px მარცხნივ გაიქცა** 🍎 "
            "და `z-index: 99999 !important` დასჭირდა — მაინც ადამიანი ხარ ✅"
        ),
        fail_reply="",
        is_css_troll=True,
    ),
    CaptchaSpec(
        question="რამდენია **კვადრატის ფართობი**, თუ გვერდი = `12`?",
        accepted_answers=("144", "ასორმოცდაოთხი"),
        success_reply="✅ **Verified Human!** `12 × 12 = 144` — ახლა React To-Do აპზე გადადი ⚛️",
        fail_reply="❌ **CAPTCHA ჩაიჭრა!** `12 × 12 = 144` იყო — *ვის არ მოსვლია* 🤖📐",
    ),
)

# ---------------------------------------------------------------------------
# 9. VIP-specific silent reaction emojis
# ---------------------------------------------------------------------------
VIP_REACTION_EMOJIS: tuple[str, ...] = (
    "🧢",
    "🤖",
    "📐",
    "⚛️",
    "🎨",
    "🐍",
    "💜",
    "📸",
    "🤓",
    "🚦",
    "🦎",
    "🔍",
)


def check_captcha_answer(spec: CaptchaSpec, content: str) -> bool:
    if spec.is_css_troll:
        return True
    cleaned = content.strip().lower()
    if not cleaned:
        return False
    tokens = re.findall(r"[0-9a-zA-Zა-ჰ]+", cleaned)
    for expected in spec.accepted_answers:
        exp_clean = expected.strip("\"'°").lower()
        if exp_clean == cleaned or exp_clean in tokens:
            return True
    return False

