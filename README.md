# Fan Edit (GitHub Actions + Render)

1. নতুন GitHub repo বানিয়ে এই ফোল্ডারের সব ফাইল push করুন (branch: main)।
2. GitHub → Settings → Developer settings → Fine-grained token: শুধু এই repo,
   permission: Actions = Read and write। টোকেন কপি করুন।
3. render.com → New → Blueprint → repo বেছে নিন। Env vars দিন:
   GITHUB_TOKEN, GITHUB_REPO (user/repo), APP_PASSWORD (যেকোনো পাসওয়ার্ড)।
4. Render-এর URL খুলে (username যা খুশি, password = APP_PASSWORD) form পূরণ করে Run দিন।
5. Run শেষ হলে (কয়েক মিনিট) পেজ রিফ্রেশ করে download লিংকে zip নামান।

নোট: Movie/গান direct download URL হতে হবে। Artifact ৭ দিন থাকে।
Render free প্ল্যান ১৫ মিনিট idle থাকলে ঘুমায়, প্রথম লোডে কয়েক সেকেন্ড লাগে।
