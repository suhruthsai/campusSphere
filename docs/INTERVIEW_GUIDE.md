# CampusSphere: interview guide

Written 24 December 2026 from reading the code. Backend paths start from `backend/app/`, frontend paths from `src/`.

## 1. The main idea

CampusSphere has 76 database tables and about 306 API endpoints. Nobody can explain all of that in an interview, and nobody will ask you to.

**Know 6 modules deeply. Know the others in one line. The fake and unused code has been removed.**

Do not delete working modules. Deleting them takes time and can break the ones you need. Just don't demo them.

## 2. Every module: what to do with it

### Learn deeply (these 6 are "your project")

| # | Module | Why it is good for you |
|---|---|---|
| 1 | Login and roles | Every interviewer asks about security |
| 2 | Certificate approvals with QR check | Your best story: a real problem, clear steps, easy to demo |
| 3 | Timetable and substitutions | Shows logic: finding clashes between classes |
| 4 | Attendance | Everyone understands it; has simple maths and rules |
| 5 | 3D campus and shortest route | Looks great; uses a known algorithm (Dijkstra) |
| 6 | Mitra, the AI assistant | Shows modern AI used safely |

### Know in one line (mention, don't demo)

| Module | Your one line |
|---|---|
| Joining | A new student uploads documents, the office checks them, fees are paid in test mode, then the student is enrolled |
| Leaving | Seven units clear the student's dues, then certificates and the TC are issued |
| Document locker | Students keep files and share them by a link that expires and can be cancelled |
| Placements | Shows drives a student is eligible for and tracks registrations |
| Notices | Messages sent only to the right department, year or section |
| Feedback | Anonymous course feedback |
| Users, rooms, buildings | Admin pages to manage basic data |

### Don't bring up yourself (keep the code)

| Module | If they ask |
|---|---|
| Course outcomes (OBE), NAAC, NBA, results, research, institution records | "These are extensions that prepare accreditation reports from data the college already has. My focus was the core modules." |
| Room utilisation (machine learning) | Use the honest answer in section 7 |
| Department report, desk turnaround | "Reports built from the same data" |

### Already removed (24 December 2026)

This was fake or unused. It is gone from the branch `cleanup/remove-fake-code`.

| Removed | Why |
|---|---|
| Parking and crowd "AI forecast" | Invented numbers with a fake "91% confidence" |
| Library, crowd and attendance monitoring pages | Random or sample numbers; no menu opened them |
| Driving route with fake free parking spots | No parking sensors exist. The walking route stays |
| Occupancy bar on the Buildings admin page | It always showed 0% |
| Events feature | Empty and not shown on any page |
| Old labs and telemetry table code | Not used by any page |
| React Query, `@react-three/fiber`, `@react-three/drei` | Installed but not used |

**The Labs page stays.** It is not empty: it shows the college's 13 labs from the rooms list and timetable.

The parked cars in the 3D campus are only scenery. If asked, say: "There are no parking sensors, so the cars are decoration."

## 3. What to say first

### 30 seconds

> CampusSphere is a web application for a college. Students, teachers, the HOD, the Principal and the office all use the same system. The main problem I picked is paperwork: to get a bonafide certificate, a student walks from desk to desk for signatures. In CampusSphere the student applies online and the system checks the college records. A simple request can be issued at once, and an unusual one goes to the right people. The student downloads a PDF with a QR code that anyone can check. It also has timetable, attendance, a 3D campus map and an AI assistant. I used React, FastAPI and a SQL database.

### Add this for 2 minutes

> The frontend is React. It calls REST APIs written in Python with FastAPI. Login uses JWT tokens, and the server checks permission on every protected request. The interesting part is the approval chain. It is not fixed in code for each student. The system checks the request first, then picks the shortest safe route: no approver, only the HOD, or mentor, HOD and Principal. It finds the real people for that student when they apply. The assistant, Mitra, can prepare a request by chat, but only the student can confirm it.

**Be exact about usage.** Say "built for my college" or "a pilot with generated data". Say "used by the college" only if real people are using it today.

## 4. The architecture (practise drawing this)

```
Browser: React + Vite + Tailwind, Three.js for 3D
   |  HTTPS, JSON, JWT token        |  WebSocket (timetable changes)
   v                                v
FastAPI (Python)
   |- Router          which URL goes to which function
   |- Auth            who are you, what may you do
   |- Pydantic        is the input valid
   |- Module logic    approvals, attendance, timetable
   |- SQLAlchemy      Python objects <-> SQL tables
   v                                |
SQLite on my laptop                 +--> Groq (AI model)
PostgreSQL when deployed            +--> File storage (disk or S3-compatible)
```

It is live: Vercel (frontend), Render (backend), Neon (PostgreSQL). Render's free plan can sleep when nobody uses it, so open the site a few minutes before the interview.

## 5. The 6 modules in detail

### Module 1: Login and roles

**Files:** `core/security.py`, `core/roles.py`, `api/v1/endpoints/auth.py`, `src/context/AuthContext.jsx`

1. The user enters email or roll number, and password.
2. The server compares the password with a **bcrypt hash**. The real password is never stored.
3. If the person turned on the **second step**, they also enter a 6-digit code from an app on their phone.
4. The server makes a **JWT**, valid for 24 hours, and puts it in an **HttpOnly cookie**. The browser sends it by itself; page scripts can't read it.
5. On every request the server checks the token **and** loads the user from the database, so a blocked user loses access at once.

**Two levels of role**
- Account type: student, faculty, staff, admin.
- Position: HOD, Principal, class in-charge. These are rows in the `approver_assignments` table, because one teacher can hold several positions and they change every year. The mentor is saved in each student's profile.

**Extra protection:** too many wrong passwords are blocked for a time; a password change cancels old tokens; there is no public sign-up.

**The second step (`core/totp.py`):** the phone and the server share one secret, scanned once as a QR code. Every 30 seconds both calculate the same 6 digits from the secret and the clock. Nothing is sent by email or SMS. A code works only once. Five wrong codes and the account must wait. There are 8 recovery codes for a lost phone, and an admin can turn it off. It is optional for now.

### Module 2: Certificate approvals (your star story)

**Files:** `student_services/autoissue.py`, `student_services/catalog.py`, `student_services/workflow.py`, `student_services/pdf.py`, `api/v1/endpoints/services.py`

1. The student picks a certificate and a purpose.
2. The server checks: profile complete? allowed? same request already open? The parent's name and gender are asked only once.
3. For a bonafide or NOC, `decide()` checks the college records and picks one of three routes (table below). Then `resolve_chain` finds the real approvers.
4. The request is saved with `current_step = 0`.
5. Only the person at the current step can approve (an admin can step in, and this is recorded). A rejection needs a reason.
6. After the last approval the status becomes `approved`.
7. The PDF is made with a QR code. The QR opens a public page that says if the document is valid.

| Route | When | Who approves |
|---|---|---|
| Instant | Everyday bonafide, every check passes, and the Principal has switched the rule on | Nobody. The PDF is ready in seconds |
| One approval | NOC for a passport, an entrance exam or a hackathon of up to 3 days. Also an everyday bonafide while the rule is off, or if it has a fee | HOD |
| Full check | Internship, part-time work, "Other", or **any failed check** | Mentor → HOD → Principal |

**The checks:** on the roll list with the same name, year and section; not leaving the college; this certificate not issued already; and for an NOC, sensible dates and enough attendance (75%).

**Status flow:** `awaiting_payment` (only if there is a fee) → `in_review` → `approved`, or `rejected`, or `cancelled` (by the student). A wrong certificate that was already issued becomes `revoked`, and its QR page says so. Exam Cell documents have one more stage, `processing`, before approval. This is called a **state machine**.

**Good points to mention**
- The nine document types are written as **data**, so most new certificates need a new entry, not new logic.
- The student's details are **copied** into the request. If the profile changes later, the old certificate does not change.
- If one person holds two steps in a row, one click completes both.
- **A failed check never rejects the student.** It sends the request to people, with the reason shown.
- **The rule starts off.** Only the Principal or an admin can switch it on, and the certificate names who did. It never says the Principal approved it personally.
- The parent's name is left off an instant certificate if the college records don't have it, because only the student typed it.
- An approver can approve several together. A request late by 24 hours is marked for the approver, and after 48 hours the HOD sees it too. These are messages inside the app, not emails.
- TC and conduct certificates still need no-dues and people. Marks documents still go to the Exam Cell.

### Module 3: Timetable and substitutions

**Files:** `api/v1/endpoints/timetable.py`, `api/v1/endpoints/substitutions.py`, `core/realtime.py`

1. Each timetable row has day, start, end, section, subject, teacher, room.
2. When a teacher is absent, the HOD picks a replacement for **one date**.
3. The server checks that the replacement is free.
4. The substitution is stored separately. **The main timetable never changes.**
5. Open screens update through a WebSocket.

**Learn this line. It is a common question:**

```python
a.start < b.end and a.end > b.start      # two time periods overlap
```

Example: 10:00–11:00 and 10:30–11:30 overlap. 10:00–11:00 and 11:00–12:00 do not.

### Module 4: Attendance

**Files:** `attendance/core.py`, `api/v1/endpoints/attendance.py`, `models/attendance.py`

1. The teacher opens the class. Everyone is present by default.
2. The teacher marks only the absent and late students.
3. One **session** is saved (class + date) and one **mark** per student.
4. Teachers can edit for 24 hours. After that it locks.

**Rules:** 75% is the target. 65% to 75% needs condonation. Below 65% is detained. Late counts as attended.

**The maths** (held = 40, attended = 32, target 75%)
- Percentage = 32 / 40 = 80%
- Classes you can miss = `floor(32 / 0.75 - 40)` = floor(2.67) = **2**
- If attended is 28 (70%), classes needed in a row = `ceil((0.75 × 40 - 28) / 0.25)` = **8**

**Database point:** a UNIQUE rule on (class, date) and on (session, roll number) stops duplicate attendance.

### Module 5: 3D campus and shortest route

**Files:** `src/components/three/SuhruthDigitalTwin.jsx`, `src/components/three/sceneOptimizer.js`, `api/v1/endpoints/routing.py`

1. The campus is built with Three.js: a scene, a camera, lights and a renderer.
2. A click sends an invisible line from the camera (a **raycaster**) to find which building you touched.
3. Paths are a **graph**: points are nodes, roads are edges, the distance is the weight.
4. **Dijkstra** finds the shortest path.
5. To make it faster, still objects with the same material are **merged**, so the graphics card gets fewer draw calls.

**Dijkstra in simple words:** start at distance 0. Always visit the nearest unvisited point. Update its neighbours if this way is shorter. Stop at the destination.

**Weak point to know:** the 3D file is 5,395 lines. Say: "It grew too large. Next I would split it into buildings, controls and navigation."

### Module 6: Mitra, the AI assistant

**Files:** `api/v1/endpoints/guide.py`, `ai/agent.py`, `knowledge/` (`documents.py` reads PDFs, `search.py` finds, `answers.py` keeps answers steady)

**In one line:** "Mitra answers only from the college's own website and PDFs, shows the document and page, and gives the same answer every time."

1. The user asks a question in English, Hindi or Telugu.
2. The server sends it to an AI model on Groq with a list of **tools** the model may use.
3. The model picks a tool, such as "search college information" or "my requests".
4. **My server** runs the tool with that user's permissions and returns the result.
5. The model writes the answer. There are at most 5 tool rounds.

**The documents:** 336 website pages and 279 college PDFs. Each PDF is read page by page. Scanned pages are read with **OCR** (Tesseract). Words it can't read are marked `[unclear]`, so the AI can't guess them.

**Search:** it uses **BM25**, which ranks passages by matching words. Rare words count more. A newer document beats an older one. It does not use a vector database. This way of answering (search first, then write from what was found) is called **RAG**.

**Why the answer is the same every time:**

1. The **server** searches first, so the same question starts from the same passages.
2. The AI's randomness (temperature) is set to 0.
3. The first checked answer is **saved**. The same question gets the saved answer until the documents change.
4. Fees, placement and NIRF figures have a **fixed reply** in three languages, because the college's readable documents don't give them. She says so and gives the phone number. The founding year (1981) is also fixed: the website states it, but "college" is on every page, so search couldn't pick the right one.
5. Before an answer is shown, the code checks that **every number and date in it is in the passages**. If not, the AI must correct it. If it is still wrong, she says she can't confirm it.

Staff can see and correct saved answers on the page "Mitra's knowledge". Personal questions ("my attendance") are never saved.

**Personal questions:**

- "What is my attendance?": the **server** writes the reply itself, using the same calculation as the Attendance page. The AI is not used, so the number can't be wrong or change.
- "What are my marks?": a fixed reply. The app doesn't show students their marks.
- "What is Ravi's attendance?": refused, even for staff. The student comes only from the **login token**, never from a name or roll number typed in the chat.

**Guardrails (what stops Mitra going wrong):**

- **Role limits are on the server.** Each role is offered only its own tools. I tested with a fully tricked AI that asked for everything, and it got no other student's records.
- **Someone in danger** (for example, talk of suicide): she always gives the free government helpline, Tele MANAS 14416, and 112. The AI is not involved.
- **Invented numbers:** every number in an AI answer must come from the documents, the app's data or the chat. If not, she searches and tries once more, then says she couldn't confirm it.
- **Privacy:** phone numbers, roll numbers, emails and students' full names are removed before a question is logged, and such answers are not saved. Some college pages list students' roll numbers; these are removed before Mitra reads the page.
- **Off-topic requests** (write a program, an essay): politely refused, which also protects the free AI limit.

**A true story to tell:** "While testing, a scanned NAAC letter had one unreadable word, the month. The AI filled in 'December' by itself. So I marked unreadable words and added a date check. Now it can't invent a date."

**Weak point to know:** the check covers numbers and dates, not every word. Names can still be wrong if a scan was read wrongly. That is why the source and page are shown.

**Safety:** Mitra cannot submit a request. It prepares one with a signed token that lasts 15 minutes. The student must tap Confirm, and then all the normal checks run again.

## 6. Questions they will probably ask

**Why FastAPI?** It checks input automatically, creates API documentation at `/docs`, and I needed Python for the AI and PDF parts.

**Why SQL and not MongoDB?** College data is connected: students, sections, subjects, attendance. SQL gives relations, unique rules and transactions.

**Why SQLite and PostgreSQL?** SQLite needs no setup on a laptop. PostgreSQL handles many users writing together. SQLAlchemy lets most of the code stay the same.

**Why JWT?** The API is separate from the frontend, and a token is simple to send with each request. I still check the user in the database, so I can block someone at once. The cost is one extra query.

**Why not Firebase login?** "Firebase would work too, and it can be made private. I kept my own login for three reasons. Only the college creates accounts, so I don't need public sign-up. My roles, such as HOD and Principal, are in my SQL database, so the server has to check them there anyway. And building it taught me hashing, tokens and permissions. For a real launch I would add the college's Google or Microsoft login, and keep my own role checks."

Don't say "with Firebase anyone can log in, so privacy fails". An interviewer will correct it. Firebase only answers **who are you**. **What you may see** is decided by my server, whichever login is used.

**What is weak in your own login?** I must look after passwords myself. The second step is optional, so an admin who doesn't turn it on has only a password. And the limits on wrong passwords are in the server's memory, so they reset when it restarts.

**Where is the token stored? Is that safe?** In an HttpOnly cookie, so a script on the page can't read it. At first I kept it in localStorage, but there an attacker's script (XSS) could steal it, so I moved it. localStorage now has only the person's name, role and similar details, to draw the page quickly.

**Cookies bring CSRF. How do you stop it?** CSRF means another website makes the browser send a request with my cookie. Two things stop it. The cookie is `SameSite=Strict`, so it isn't sent when another site starts the request. And every change must carry a special header, which another website is not allowed to add.

**Does the HttpOnly cookie stop XSS completely?** No. A bad script still can't steal the token, but it could send requests while the page is open. React helps prevent XSS because it shows text as text, not as code.

**Can a student open an admin page by typing the URL?** The frontend blocks the page, but that is only for convenience. The real check is on the server, which returns 403.

**Authentication or authorization?** Authentication is who you are. Authorization is what you may do.

**How do you prevent SQL injection?** SQLAlchemy sends values as parameters, not as part of the SQL text.

**Can someone make a fake certificate?** They can edit a PDF, but the QR page shows the original details from our database. The checker must compare them.

**What if an approver is on leave?** An admin can act on that step, and it is recorded. A request waiting more than 24 hours at one desk is marked late.

**Why WebSocket and not polling?** Polling asks the server again and again. With WebSocket, the server sends a message only when something changes.

**What if two HODs assign the same teacher at the same moment?** Only one succeeds; the other is told the teacher is taken. "Is the teacher free?" and "save it" are two steps, so two requests could both see "free". That is a race condition. I fixed it with a lock inside the transaction: changes for the same date take turns. My test presses Assign twice at the same moment. It fails without the lock and passes with it.

**What if the database is lost?** The live server saves a copy of the database once a day, on days it is used. It is compressed, encrypted, and read back to check that every row is there. The newest 7 are kept. I tested restoring one into an empty PostgreSQL database, and every row matched. Two limits: up to a day of changes can be lost, and without the encryption key nobody can open a backup.

**How would you handle 10,000 users?** Use PostgreSQL with indexes and paging, fix the pages that run one query per class (the N+1 problem), run several servers, and move the login limits and WebSocket messages to Redis because they are in memory now.

**How did you test it?** Backend: 40 Python test suites that call the real API. Frontend: 28 tests with Vitest for login, the second step, page protection and menus. The newest backend tests also run on PostgreSQL. (Run them before the interview so you can say the current result.)

**What was the hardest part?** Suggested: the approval chain, because one person can hold many positions, people change, and old certificates must stay correct.

**What would you improve?** Split the big 3D file, add the college's Google login, make the second step compulsory for admins, run the tests automatically on every push, and use real college data.

**Did you use AI tools to build it?** Tell the truth. For example: "Yes, I used AI tools for coding. I decided the features and rules, and I can explain how the main modules work." Then be ready to open a file and prove it.

## 7. Be careful: things you must say honestly

| Topic | Say this |
|---|---|
| Attendance, placements, feedback data | "Generated pilot data, to test the system at real size" |
| Room utilisation model | "Trained on 6,647 **simulated** sessions. For rooms with history it is only about 1% better than a simple average. For new classes it is about 31% better. It needs real data before anyone should trust it." |
| Algorithm name | HistGradientBoosting from scikit-learn. **Not XGBoost** |
| Payments | "Test mode. No real payment gateway" |
| Navigation | "It follows a map graph. There is no live traffic or parking data" |

**Your college report has mistakes** (XGBoost, PostgreSQL only, wrong table names, "institutional" training data). If the interviewer may read it, correct it first. The list is in `docs/REPORT_CORRECTIONS.md`.

## 8. The demo (5 minutes)

1. **Student:** log in and show My Day. *(30 sec)*
2. **Student:** apply for a bonafide. Point at "Who approves this" and the checks, then get the PDF. *(1 min)* The Principal must switch the rule on first, on the Approvals page.
3. **Student, then HOD:** apply for an NOC for a passport, and approve it as the HOD in a second browser window. *(1 min)*
4. **Student:** open an already approved certificate and scan its QR. *(1 min)*
5. **3D campus:** click a building and show a route. *(1 min)*
6. **Mitra:** ask "Who is the head of the IT department?" twice. Show that the answer is the same, and tap the source. *(30 sec)*

Prepare before:
- Use a request that **you** submitted and approved. Generated pilot certificates always show "not valid".
- For the QR to open on a phone, the site must be online. On a laptop, open the verify link in the browser instead.
- Record a video of the demo in case the internet or Mitra fails.
- Never show the `.env` file or the passwords file on screen.

## 9. Study plan (7 days, about 2 hours a day)

| Day | Do this | You are ready when |
|---|---|---|
| 1 | Run the project. Learn sections 3 and 4 | You can draw the architecture without looking |
| 2 | Login and roles | You can explain what happens from clicking Login to seeing the dashboard |
| 3 | Certificates: read `autoissue.py` and `workflow.py` slowly | You can tell the full journey of one bonafide |
| 4 | Timetable and attendance | You can write the overlap check and the attendance maths on paper |
| 5 | 3D route and Mitra | You can do Dijkstra by hand on 5 points and explain tool calling |
| 6 | Sections 6 and 7, answers out loud | Each answer takes under one minute |
| 7 | Full demo twice, mock interview | You finish the demo in 5 minutes |

Only 2 days? Do days 1, 2 and 3 on the first day, then sections 6, 7 and 8.

**How to study one file:** open it, find the main function, write its steps in your own words, change one small thing, see what happens, then undo the change.

**Basics to revise:** React `useState` and `useEffect`; HTTP methods and codes 200, 400, 401, 403, 404, 409; SQL joins, primary and foreign keys, indexes, transactions; hashing and encryption; Git basics.

**If you don't know an answer:** "I haven't worked deeply on that part. I would start by checking..." This is much better than guessing.

## 10. What was checked for this guide

- Checked: the core code of the 6 main modules, the page list, the menus, table row counts, and the saved model's scores.
- Checked on 24 December 2026, on this computer: the frontend builds, its 28 tests pass, and all 40 backend test suites pass on Python 3.11, the version the live server uses. The double-booking, sign-in and backup tests also pass on PostgreSQL.
- Checked in a browser with test accounts on a copy of the data: login, the second step, sign-out, the admin's backup note, and turning off the second step for a lost phone.
- Checked on the live website as a visitor: the home and login pages, Mitra, and that private data asks for a login.
- **Not checked:** the live pages after login, and the full demo in a browser.
- Before running the tests in `.venv`, install the missing packages: `pip install -r backend/requirements.txt`.
- The one-line modules were read only in outline.
