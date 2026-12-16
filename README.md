# FitZone Gym Membership and Attendance System

Developed by Khushal Rathod for Conzapp Technologies LLP, Bhavnagar.
Stack: Python Flask + SQLite (Flask-SQLAlchemy, Flask-Login, Flask-WTF), Bootstrap 5.3, Chart.js, qrcode, openpyxl.

## Android

Get `FitZone.apk` from [GitHub Releases](https://github.com/Kevin-Parekh/fitzone/releases). It supports 64-bit devices running Android 7.0 or later. Open the APK on the phone and allow installation from the issuing app if Android asks.

On first launch, create the phone's admin account and choose whether to add the editable starter catalogue. The APK embeds the Flask backend, SQLite database, web assets, font files and workout media. Memberships, local accounts, the trainer workspace, attendance, fitness plans, payments recorded at the desk and reports work without a network connection. Camera access is optional and is requested for QR check-in. The check-in screen also accepts a pasted code or a member selection.

Each installation has its own gym records and accounts. To manage real records, use the phone as the primary gym desk device. Android installs start with an empty database and have no automatic sync with a desktop or a second phone. Use **Settings → Export backup** to save the SQLite database and uploaded photos outside the app. Keep the ZIP private because it contains gym records. Uninstalling the app clears its on-device copy. The ZIP can be recovered into a desktop install by placing `fitzone.db`, `fitness_uploads/` and `food_photos/` under `instance/`, and moving the files from `members/` to `static/uploads/members/`. Stop the desktop server before replacing data and keep a copy of the original database.

On Android, everyone signs in using their local mobile number and password. The web edition can be configured for Google sign-in. Online checkout remains a simulation in both editions. An existing desktop SQLite database must be transferred separately if its data is needed.

### Build the APK

Install a JDK (17), Android SDK Platform 35, Python 3.11, Node.js and Gradle 8.11.1.

```sh
cd android
npm ci --ignore-scripts
npm run bundle-assets
gradle :app:assembleDebug
```

Find the installable debug APK at `android/app/build/outputs/apk/debug/app-debug.apk` from the repository root. The [Android workflow](https://github.com/Kevin-Parekh/fitzone/actions/workflows/android.yml) builds a signed release APK, verifies the signature, and runs a first-launch and restart test in airplane mode on an emulator.

## Setup (Windows)

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python seed.py        (creates instance/fitzone.db with demo data - wipes old data)
python app.py
```
Open http://127.0.0.1:5000

macOS / Linux: use `source venv/bin/activate` instead of `venv\Scripts\activate`.

## Demo logins

| Role   | Mobile     | Password  |
|--------|------------|-----------|
| Admin  | 9999999999 | admin123  |
| Member | 9876543210 | member123 |

All other demo members use password `member123`.

## Pages (19 + helpers)

Public: `/`, `/login`, `/register`
Member: `/member`, `/member/payments`, `/member/attendance`, `/member/workout`, `/member/profile`, `/receipts/<receipt_no>` (own only)
Admin: `/admin`, `/admin/members`, `/admin/members/<id>`, `/admin/members/<id>/membership`, `/admin/payments/new`, `/admin/plans`, `/admin/checkin`, `/admin/workouts`, `/admin/reports`, `/admin/settings`
Both: `/change-password`, `/logout`

## Business rules implemented

BR01 end date = start + months - 1 day | BR02 renewal starts day after current end | BR03 expired when end < today |
BR04 only active members can check in | BR05 one check-in per day (DB unique constraint) | BR06 cannot pay more than due |
BR07 expiring = within 7 days | BR08 photo jpg/png up to 2 MB | BR09 members see only their own data (403)

## Quick test (PRD checklist)

1. Add member, assign Monthly from 1 Dec -> end date 31 Dec.
2. Renew an active member -> new start = old end + 1 day.
3. Record payment above the due amount -> rejected.
4. Open a receipt and press Print.
5. Check-in desk: paste a member's QR token (shown on member detail page) -> saved. Again -> "Already checked in".
6. Check in an expired member (e.g. Amit Raval) -> red "Membership expired".
7. Log in as member and open another member's receipt URL -> 403 page.
8. Dashboard expiring list shows the 3 seeded members. Reports -> Export to Excel totals match the screen.

## Notes

### Temporary payment gateway

Members can open **Payments → Try demo checkout**, or use **Pay online · Demo** on an unpaid membership. Admins can use **Payment → Try demo gateway** or a member's **Try demo checkout** link.

The local FitZone Pay preview supports UPI, card and netbanking selections, successful and failed results, cancellation, retry and a printable demo confirmation. It works without any API keys or gateway account. No payment credentials are requested and no bank requests are made. A sample monthly plan is available even before memberships have been assigned.

Demo orders live temporarily in the signed browser session. Membership amounts come from the server. Demo attempts never create real receipts, reduce membership dues, activate a membership or change revenue reports. This is a local simulation, not a Razorpay test-mode integration.

Run `python tests/check_demo_payments.py` for isolated checkout, ownership, CSRF, replay and accounting checks.

### Design and checks

- Black and white themes are available from the sun/moon control in the header on every page. The selected theme is saved in the browser.
- Public, admin and member layouts adapt to mobile, tablet and desktop. Wide data tables scroll horizontally within their cards.
- Gym photographs and the workout video are bundled in `static/media`; the video plays on demand on the home and member workout pages. Media sources are recorded in `static/media/CREDITS.md`.
- To verify pages, permissions, media, CSRF and exports without resetting the real database, run `python tests/check_ui.py`. It seeds a separate temporary SQLite database and removes it afterwards.

- Internet is needed only for CDN files (Bootstrap, Icons, DM Sans and Barlow Condensed fonts, Chart.js, html5-qrcode camera scanner).
- Run `python seed.py` again any time to reset the demo data.
- Set `SECRET_KEY` in a `.env` file for any real deployment.

## Diet & Fitness Management

Install the updated requirements in the existing environment, then restart `app.py`.
Startup adds the fitness tables and default categories to `instance/fitzone.db`.
It preserves existing accounts, memberships, payments, attendance and legacy workouts.
Do not run `seed.py` to upgrade an existing database: it resets gym data.

Admin workflow:

1. Open **Fitness** in the header. Manage fitness goals, diet categories, food items and exercise categories/library.
2. Open **Trainer access** to create trainer logins, select their assigned members and grant diet/assignment permissions.
3. Create a diet or workout plan for 7, 15 or 30 days. Fill each day in the schedule builder. A meal supports multiple foods, quantities, reference units and calculated nutrition. Workout days contain exercises or an explicit rest day. Copy duplicates a day into other empty days only.
4. Open a member from the fitness dashboard. Record a dated initial assessment with measurements, food/egg preferences, allergies, restrictions and health limitations.
5. Assign a complete active diet plan, workout plan, or both, with a matching duration and assigned trainer. End dates are inclusive. Separate diet and workout assignments are supported. Overlapping assignments of the same kind are blocked until the old assignment is paused, completed or cancelled.
6. View daily progress, record follow-up/final assessments and open **Progress & results**. Save a report snapshot when a permanent dated result is needed.

Trainers see only members linked to them by Admin. They can record assessments, manage their own workout plans, add remarks and view reports. Diet creation and plan assignment require the separate Admin grants. Category, food and exercise library management remain with Admin.

Members open **My Diet & Fitness** from the header or dashboard. They can browse assignment history and the calendar, mark dated meals/exercises complete, and record water, optional weight and remarks. Assigned schedules are read-only. Completion is an explicit saved state, so repeated requests cannot create duplicate completion counts. Future dates and paused/cancelled assignments cannot be logged.

Diet validation checks vegan/vegetarian/non-vegetarian compatibility, eggs and recorded food allergens/restriction tags, ingredients, names and dislikes. Staff must maintain accurate food metadata. Admin may authorize a conflicting assignment only with an explicit recorded override reason. Recorded injuries/health limitations also require acknowledged review and trainer instructions before assignment.

Assignments store a full schedule and assessment snapshot. Editing or archiving a library plan does not rewrite assigned plans or recorded progress. Assessments are dated history entries; saved result reports preserve the measured values present at saving. The existing `users` and `workout_plans` tables are reused. SQLite foreign keys and unique daily activity constraints are enabled.

Reports use completed activities divided by scheduled activities on elapsed days; future activities are excluded. Attendance uses recorded gym check-ins divided by elapsed calendar days, including rest days. Final measurement comparisons appear only after an actual final assessment is recorded for that assignment; daily weights do not fabricate final results.

**Printable forms** provides A4 assessment, diet, workout and progress documents. Each supports browser printing and a direct PDF download through ReportLab. Optional before/after photos are validated, re-encoded without metadata and stored privately under `instance/fitness_uploads`; access follows member/trainer permissions. Print documents use a white background in both website themes.

Run the isolated regression suites without modifying the gym database:

```powershell
python tests/check_fitness.py
python tests/check_ui.py
python tests/check_demo_payments.py
```

`tests/preview_fitness.py` optionally starts an isolated sample-data browser preview on port 5055. Its test accounts and assessments are never inserted into the gym database.

### Starter plans and the public website

Run `python seed_fitness_plans.py` once to add the starter catalogue. It adds missing standard memberships, 45 editable diet plans (5 goals × 3 preferences × 3 durations), 15 workout plans, food items and exercises. It preserves existing membership prices, archived templates, edits and all member data. It never creates assessments or assigns sample plans to members. Diet quantities and nutrition are illustrative; staff personalize templates after assessment.

The home page shows the published fitness programmes and active membership prices. Public programme pages support duration, preference and day selection. Only explicit `fitness_program_templates` entries are public; custom plans and member assessments remain protected. In a starter diet's Edit form, Admin can uncheck **Publish this sample on the home page**. Archiving either the diet/workout or deactivating its goal/category also removes the preview. Assigned member schedules remain historical snapshots.

Run `python tests/check_starter_plans.py` to verify catalogue installation, repeat safety, publication controls and public preview access.

### Food photos and Google sign-in

The starter catalogue includes illustrative photos for its 17 foods. The public plan preview switches the cover between Vegetarian, Non-Vegetarian and Vegan. Admin can upload a matching photo for a custom food in **Fitness → Food items**. These catalogue photos can appear on public plans. Member assessment photos keep their separate private storage.

Mobile login and registration require the pictured CAPTCHA. **Continue with Google** goes straight to Google and opens the FitZone member dashboard after Google verifies the account.

To enable **Continue with Google**, create a Web application OAuth client in [Google Cloud](https://console.cloud.google.com/auth/clients). Add your exact callback under **Authorized redirect URIs**, then put the matching values in the project's local `.env` and restart Flask. In a Google app in testing mode, add your Google account under **Test users**.

```dotenv
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:5000/auth/google/callback
```

Use the hostname and port you actually open in your browser. Use an HTTPS callback for a hosted site. A first Google sign-in creates a member account with the verified Google name and email. The login does not require a mobile number, FitZone password or CAPTCHA. Existing Google links keep their account status. A matching contact email alone does not link an existing mobile account. Gym memberships are assigned separately. Google client secrets belong in `.env`.

Run `python tests/check_account_access.py` to check the CAPTCHA and Google account flow with an isolated database. A live Google account check requires the configured OAuth client.

