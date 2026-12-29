# 🔥 CoachSupu · Super Study Bot 🤖

> **A/L comeback system** — Telegram bot 💬 + web apps 📱 + auto reports 📊, එකම data එකකින්.

![Python](https://img.shields.io/badge/Python-FastAPI-2563eb) ![Telegram](https://img.shields.io/badge/Telegram-Bot-229ED9) ![Hosting](https://img.shields.io/badge/Vercel-Supabase-111827)

---

## ✨ Features

### 📱 Coach App `/`
- 🏠 Countdown, සති / මාස study hours, calendar
- 📚 Study log · ✅ Habits · ⏱️ Focus · 🗓️ 90 Days
- 📈 Marks analysis · 📄 Past papers · 🎯 Z-Score
- 🏆 Achievements · 📒 Comeback Book
- 📲 Install · 📴 Offline · 🔄 Sync

### 💎 Rebuild App `/d/`
- 🎯 Daily plan · 💪 Body · 😴 Sleep · 🧠 Mind · 🌊 Urge SOS

### 🤖 Telegram Bot
- 🗣️ AI: “අද physics පැය 3ක් කළා” → confirm → save
- 🖼️ Task photos → මාසේ folder · 🔔 Reminders

---

## 👥 Groups

| Group | Topics |
|---|---|
| 🔥 Comeback | 📁 Month · 📊 Progress · ✅ Check-in · 🏆 Achievements · ❌ Mistakes · 🧭 Index |
| 📈 Mark Analyze | MCQ → SEQ → Essay → Final · 🎯 Z-Score · 📉 Weak Areas · 🧭 Index |
| 📂 Study Vault | 📒 Notes · 📄 Papers · ✅ Marking schemes · 📐 Formula |
| 🛡 Rebuild | 💎 Today · 💧 Water · 💪 Workout · 😴 Sleep · 🌊 Urges |

## ⌨️ Commands

| Command | වැඩේ |
|---|---|
| `/menu` | 🧭 Main menu |
| `/setup` | 📂 Comeback topics |
| `/analyse` | 📈 Marks charts |
| `/mark physics past mcq=40 year=2024` | ✍️ Marks |
| `/z` · `/zstat` · `/zclass` | 🎯 Z-Score |
| `/day` · `/month` · `/refresh` | 📊 Reports |
| `/do` | 🤖 AI එකට කියන්න |
| `/v notes නම` | 📂 Vault (file caption) |
| `/disc` · `/urge` · `/slip` · `/rise` | 🛡 Discipline |

---

## ⚙️ Setup

1. 🤖 **@BotFather** → token
2. 🗄️ **Supabase** → `schema.sql` run කරන්න
3. ▲ **Vercel** → repo import → env variables

| Variable | විස්තර |
|---|---|
| `BOT_TOKEN` `WEBHOOK_SECRET` | 🤖 Telegram |
| `SUPABASE_URL` `SUPABASE_KEY` | 🗄️ Database |
| `PUBLIC_URL` | 🌍 `https://your-app.vercel.app` |
| `OWNER_IDS` `PRIMARY_ID` | 👤 ඔයාගේ accounts |
| `WEB_KEY` `CRON_SECRET` | 🔐 Passwords |
| `GROUP_ID` `MARKS_GROUP_ID` `VAULT_GROUP_ID` `DISC_GROUP_ID` | 👥 Groups |
| `GEMINI_API_KEY` | ✨ AI |

4. 🔗 Webhook: `https://api.telegram.org/bot<TOKEN>/setWebhook?url=<PUBLIC_URL>/webhook&secret_token=<WEBHOOK_SECRET>`
5. 👑 Bot → group admin (Topics, Pin, Delete)

---

## 🔐 Security
- 🚫 Tokens / passwords repo එකට commit කරන්න එපා
- ♻️ Leak වුණොත් `/revoke` කරලා අලුත් එකක්

## ⚠️ Notes
- 🧮 Z-Score = **estimate** (official mean/SD නොවේ)
- 🎓 Cut-off list එක UGC handbook එකෙන් තහවුරු කරන්න

---

<p align="center">💙 Made for one comeback · <b>CoachSupu</b> 🚀</p>
