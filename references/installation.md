# התקנה מקומית

השתמשו ב־CPython 3.12 ובערכה המלאה, כולל `ui-fonts`. חבילות ה־Python נעולות לפי גרסה וגיבוב עבור macOS על Apple Silicon,‏ Linux x86_64 ו־Windows x86_64. התקנה נקייה והפקת פונט נבדקו ב־macOS על Apple Silicon ובמכולת Linux x86_64 מקומית באמולציה. קובץ הנעילה ל־Windows נבדק מול ההורדות. התקנה והרצת הסקיל ב־Windows עדיין טעונות בדיקה במערכת היעד.

## סביבת Python

מתוך תיקיית הסקיל הריצו את הפקודות הבאות. החליפו את `PATH_TO_NEW_VENV` בנתיב לסביבה חדשה. הפקודה הראשונה מציגה היכן תיווצר הסביבה, מה גודל ההורדה ואילו חבילות יותקנו. הפקודה השנייה מבצעת את ההתקנה.

```sh
python -B install.py PATH_TO_NEW_VENV
python -B install.py PATH_TO_NEW_VENV --confirm
```

להתקנה ללא רשת, הוסיפו לשתי הפקודות `--wheelhouse DIRECTORY` עם תיקייה המכילה את חבילות ה־wheel הנעולות לפלטפורמה. אחרי ההתקנה הריצו `studio.py doctor --check` במפרש שבסביבה החדשה (`bin/python` או `Scripts/python.exe`). ודאו ש־`local_runtime` הוא `true` וש־`interface_font` הוא `verified`. השגיאה `UI_FONT_PACK_REQUIRED` מציינת שחסרים משאבי תצוגה תקינים. חלצו מחדש את הערכה המלאה.

אם התקנה נקטעה, בחרו תיקיית סביבה חדשה ונסו שוב. להסרה מחקו את סביבת ה־Python ואת תיקיית הסקיל שהותקנו. פרויקטי עיצוב נשמרים בתיקיות נפרדות.

## היכן להציב את הסקיל

התיקיות הבאות יחסיות לשורש סביבת העבודה. מיקומי ההתקנה הנתמכים ב־`host.py` מפורטים כאן. ודאו שהסקיל מופיע במארח שבחרתם ושיש גישה לפקודות המקומיות ולהגהת HTML.

| מארח | תיקיית הסקיל |
| --- | --- |
| Codex | `.agents/skills/hebrew-type-design` |
| Claude Code | `.claude/skills/hebrew-type-design` |
| Gemini CLI | `.gemini/skills/hebrew-type-design` |
| Cursor | `.cursor/skills/hebrew-type-design` |

בהורדת Source code (zip) מ־GitHub חלצו את הארכיון והעתיקו את תוכן התיקייה העליונה ליעד המתאים. להתקנה באמצעות הכלי בחרו את קובץ ההתקנה המצורף לגרסה ושמרו את ערך SHA-256 שמופיע לצדו. בשורש ערכת ההתקנה נמצא `SKILL.md`. אפשר להתקין את קובץ ההתקנה שנבדק באמצעות `python host.py HOST WORKSPACE REVIEWED_ZIP --sha256 REVIEWED_DIGEST`. בחרו `codex`,‏ `claude`,‏ `gemini` או `cursor`. הפקודה משווה את גיבוב ה־ZIP לערך שסיפקתם ומציגה את היעד. הוסיפו `--confirm` להעתקת הקבצים לתיקייה חדשה. במארח ללא תצוגה חזותית בקשו מהמשתמש לפתוח את ההגהה המקומית ולבחון אותה.
