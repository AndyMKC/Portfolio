# StorySpark - Firebase Auth Setup Guide

This document covers the manual steps required to configure Firebase Authentication for the StorySpark login page (`/login`).

## Prerequisites

- Google Cloud project: `storyspark-5555555`
- Cloud Run service deployed: `storyspark-service-prod`
- Domain: `storyspark-service-prod-453336860824.us-west1.run.app`

---

## One-Time Firebase Console Setup

### 1. Create/Link Firebase Project

1. Go to [Firebase Console](https://console.firebase.google.com/)
2. Click **Add project** → Select existing GCP project: `storyspark-5555555`
3. Follow prompts (disable Google Analytics if not needed)
4. Wait for project provisioning

### 2. Enable Authentication Providers

1. In Firebase Console: **Authentication** → **Sign-in method** tab
2. Click **Google** provider
3. Enable: **Enable**
4. **Project support email**: Select your email
5. **Save**

### 3. Add Authorized Domain

1. In Firebase Console: **Authentication** → **Settings** tab → **Authorized domains**
2. Click **Add domain**
3. Enter: `storyspark-service-prod-453336860824.us-west1.run.app`
4. **Save**

### 4. Create Web App

1. In Firebase Console: **Project Settings** (gear icon) → **General** tab
2. Under **Your apps**, click **Web app** (`</>` icon)
3. **App nickname**: `StorySpark Web`
4. **Register app**
5. **Copy the config object** (you'll need these values):
   ```javascript
   const firebaseConfig = {
     apiKey: "AIzaSy...",
     authDomain: "storyspark-5555555.firebaseapp.com",
     projectId: "storyspark-5555555",
     storageBucket: "storyspark-5555555.appspot.com",
     messagingSenderId: "123456789",
     appId: "1:123456789:web:abcdef123456"
   };
   ```

---

## Terraform Deployment

The Terraform configuration creates the Firebase project and web app automatically:

```bash
cd case_studies/StorySpark/src/infra/gcp/main
terraform init
terraform apply
```

After apply, Terraform outputs the Firebase config:

```bash
terraform output firebase_web_app_config
```

---

## Inject Config into Login Page

### Option 1: Manual (one-time)

Edit `case_studies/StorySpark/src/app/static/login.html` and replace lines 105-110 with your actual Firebase config from Step 4.

### Option 2: Automated via CI/CD (recommended)

The GitHub Actions workflow can inject the config during deployment:

1. Add Firebase config as GitHub Secrets (one-time):
   - `FIREBASE_API_KEY`
   - `FIREBASE_AUTH_DOMAIN`
   - `FIREBASE_PROJECT_ID`
   - `FIREBASE_STORAGE_BUCKET`
   - `FIREBASE_MESSAGING_SENDER_ID`
   - `FIREBASE_APP_ID`

2. The workflow uses `sed` to replace placeholders in `login.html` before building the Docker image.

---

## Testing

1. Deploy the application
2. Visit: `https://storyspark-service-prod-453336860824.us-west1.run.app/login`
3. Click **Sign in with Google**
4. After sign-in, you'll see:
   - Your email
   - Google ID token (copyable)
   - Link to `/docs` (Swagger UI)
5. Go to `/docs` → Click **Authorize** → Paste token → **Authorize**

---

## How It Works

- **Firebase UI** handles the Google OAuth flow
- Returns a standard **Google ID token** (JWT)
- Your backend (`auth.py`) validates it via Bearer token
- Token valid for 1 hour, refreshable client-side
- Works with existing rate limiting and logging

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Firebase: Error (auth/unauthorized-domain)" | Add Cloud Run URL to Authorized domains in Firebase Console |
| "Firebase: No Firebase App '[DEFAULT]' has been created" | Check `firebaseConfig` values in `login.html` |
| Sign-in works but token invalid | Ensure backend `auth.py` uses `google.oauth2.id_token.verify_oauth2_token` (it does) |
| CORS errors | Firebase handles OAuth redirect; ensure Authorized domains is correct |

---

## Security Notes

- Firebase config (apiKey, etc.) is **public by design** - safe to embed in client HTML
- Only the **Authorized domains** restriction prevents misuse
- Tokens are short-lived (1 hour), signed by Google
- Backend validates signature and `email` claim