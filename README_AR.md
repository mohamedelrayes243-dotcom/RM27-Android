# RAYES MANAGER 2027 — مشروع Android APK

هذا مشروع Android WebView يضم نسخة اللعبة v6.4 محلياً داخل التطبيق، ويُبنى إلى APK عبر GitHub Actions.

## البناء من الهاتف دون كمبيوتر
1. فك ضغط `RM27_ANDROID_APK_PROJECT.zip` على الهاتف (أو ارفع ZIP كما هو إلى خدمة تدعم رفع مشروع إلى مستودع GitHub).
2. أنشئ مستودعاً جديداً على GitHub باسم `RM27-Android`.
3. ارفع محتويات هذا المجلد إلى جذر المستودع، مع تضمين مجلد `.github`.
4. افتح تبويب **Actions** واسمح بتشغيل GitHub Actions إذا طلب ذلك.
5. شغّل **Build RM27 APK** عبر **Run workflow**.
6. بعد انتهاء البناء بنجاح، افتح تشغيل Workflow ثم نزّل Artifact باسم `RM27-debug-apk`.
7. فك ضغط Artifact وثبّت `app-debug.apk` على هاتف Android. قد تحتاج السماح بالتثبيت من هذا المصدر.

## معلومات تقنية
- Application ID: `com.rayes.rm27`
- Min Android: Android 6.0 (API 23)
- Target/Compile SDK: 35
- اللعبة محمّلة من `app/src/main/assets/index.html` ولا تحتاج ملف HTML منفصلاً.
- التخزين المحلي في WebView مفعّل (DOM Storage) لحفظ بيانات الويب محلياً.
- بعض الصور أو الخدمات الخارجية داخل HTML قد تحتاج اتصال إنترنت.

## تنبيه
هذا مشروع APK قابل للبناء، وليس ملف APK مبنياً مسبقاً. GitHub Actions هو الذي ينتج APK بعد رفع المشروع وتشغيل Workflow. النسخة الناتجة Debug APK للتجربة والتثبيت المباشر، وليست نسخة متجر موقعة بمفتاح إصدار خاص.
