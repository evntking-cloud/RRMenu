# Menu Ingredient Calculator — Free Cloud Edition

আপনার HTML calculator-কে Python Flask + PostgreSQL backend-সহ multi-computer সংস্করণে সাজানো হয়েছে। Free deployment প্রস্তাব: **Render Free Web Service + Neon Free PostgreSQL**। Render app-এর local disk স্থায়ী নয়; তাই database backup snapshot PostgreSQL-এই রাখা হয়। Settings থেকে প্রত্যেক computer-এ local/synced backup folder আলাদা করে বেছে নেওয়া যায়।

## Included

- Bengali app, English food names, উন্নত স্পষ্ট-contrast light/dark UI, drag/drop menu selection ও customer invoice print
- Custom party-menu builder-এ আগে category, তারপর ওই category-র item বেছে line/alternative যোগ করার ধাপ
- একই HTTPS URL দিয়ে একাধিক computer-এ shared data; role/permission control, login session, CSRF, revision conflict protection
- Bazaar-price admin lock/unlock; default unlocked
- Admin-দের জন্য Chaldal Rice/Meat listing থেকে কিছু ingredient-এর online price suggestion; locked item skip, review/approve করার পরই Save
- Database-এ latest ও daily JSON snapshot (শেষ ১২০ দিন) + manual backup record (শেষ ১০০); Settings-এ প্রতি browser/computer-এ folder picker দিলে সেখানে `latest.json` ও `daily-YYYY-MM-DD.json` লেখা হয়
- Render Blueprint `render.yaml`, Windows local demo launcher, Bengali guide

## Free-tier trade-offs — আগে পড়ুন

Free hosting business-critical/always-on system নয়। Render Free web service ১৫ মিনিট idle থাকলে sleep করে, তাই পরের request-এ wake-up delay হতে পারে; Render-এর free service restart-ও হতে পারে [Render Free Flask hosting](https://render.com/hosting/flask)। Neon Free database-এ ১ GB/project, ১০০ CU-hours/month, ৫ GB network transfer; compute ৫ মিনিট idle-এ sleep করে এবং limit ছুঁলে পরের billing period পর্যন্ত database compute suspend হতে পারে [Neon Free plan](https://neon.com/docs/introduction/plans)। Free plans ও তাদের শর্ত বদলাতে পারে—signup/deploy-এর সময় আবার যাচাই করবেন।

- Server-এর free filesystem স্থায়ী নয়; তাই app সেটিকে database বা backup-এর মূল জায়গা হিসেবে ধরে না। Backup PostgreSQL-এ থাকে।
- Settings-এর folder picker **প্রতি computer/browser-এর local folder** বেছে নেয়; server-এর C:/D: drive নয়। চাইলে ঐ computer-এর Google Drive/Dropbox synced folder নির্বাচন করুন। Chrome/Edge desktop-এ folder permission দিন; অন্য browser-এ JSON backup download করে নিজে folder-এ রাখুন। প্রত্যেক computer-এ folder একবার বাছতে হবে।
- Chaldal public catalog page official API নয়। এই সংস্করণ কেবল মেলানো যায় এমন কিছু rice/meat item সাজেস্ট করে; সব ingredient নয়। পণ্য, brand ও pack size admin-কে যাচাই করতে হবে; review ছাড়া market price বদলায় না.
- একসঙ্গে একই data বদলালে server stale update reject করে; refresh করার আগে recovery JSON download করুন.
- Free tier/SLA না থাকায় POS/urgent invoice-এর জন্য paid always-on plan ও managed database বেশি উপযুক্ত।

## Deploy — Render + Neon

1. ZIP extract করে `MenuCalc_Cloud`-এর ফাইলগুলো একটি **private GitHub repository**-তে upload করুন. Render Blueprint repository-র `render.yaml` পড়ে Python web service তৈরি করবে.
2. Neon-এ free PostgreSQL project তৈরি করুন; সম্ভব হলে Render-এর কাছের available region বাছুন. Database-এর pooled connection string (বা direct connection string) copy করুন.
3. Render-এ **New → Blueprint** থেকে GitHub repository connect করুন. `DATABASE_URL` prompt-এ Neon connection string দিন; `APP_ADMIN_PASSWORD`-এ অন্তত ১২ অক্ষরের unique password দিন. `SECRET_KEY` Render নিজে generate করবে.
4. Blueprint deploy করুন. Render URL (HTTPS) খুলে login ID `admin` ও আপনার `APP_ADMIN_PASSWORD` দিয়ে লগইন করুন. প্রথমে Settings-এ restaurant info, নতুন strong password এবং backup folder ঠিক করুন.
5. Settings → Cloud database ও backup → **এই কম্পিউটারে backup folder বাছুন** চাপুন. Chrome/Edge-এ নিজের local folder বা Drive/Dropbox synced folder বেছে দিন. অন্য computer-এ একই URL খুলে user login করুন, তারপর সেখানেও backup folder বাছুন.
6. আগের standalone app-এর ডেটা আনতে পুরোনো সফটওয়্যারে Settings → পূর্ণ backup (`.json`) নিন. Cloud app-এ প্রথম লগইনের পর Settings → Backup থেকে JSON restore করুন; restore-এর আগে বর্তমান cloud backup নিন.

> Render/Neon account আপনার হয়ে তৈরি বা sign-in/upload করা সম্ভব নয়—এই কথোপকথনে ওই account access নেই। ZIP-টি deploy-ready source, কিন্তু user-owned GitHub/Render/Neon accounts-এ repository upload ও final deploy আপনাকে করতে হবে; account password/secret এখানে পাঠাবেন না.

## Local demo (Windows)

1. Python 3 install করে `start_windows.bat` চালান. প্রথমবার dependencies install হবে.
2. Local-only demo ID `admin`, password `admin@1234`; প্রথমে password বদলান. Local SQLite data project folder-এ থাকবে.
3. `http://127.0.0.1:5000` খুলুন. এই demo এক কম্পিউটারের জন্য; multi-PC use করতে Render+Neon deploy করতে হবে.

## Validation

Python compile, browser JavaScript syntax, embedded 209 menu records, API login/authorization, stale-revision rejection, path safety, Chaldal price-suggestion parsing smoke tests চালানো হয়েছে. Render/Neon account-এ actual deploy, quota monitoring, production login ও restore test আপনাকে deploy করার পরে করতে হবে.
