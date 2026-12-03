# Password and tokens
- **STUDIO_PASSWORD** (required): Kaggle notebook → Add-ons → Secrets → Add → label `STUDIO_PASSWORD`, value = a password of 8+ characters → tick the notebook as attached. It is never written in code, logs or the website.
- **GITHUB_TOKEN** (optional): github.com → Settings → Developer settings → Fine-grained tokens → only this repo → *Contents: Read and write*. Lets Step 8 update `site/tunnel-config.json`.
- **HF_TOKEN** (optional): huggingface.co → Settings → Access Tokens (read). Helps with rate limits. If a model page asks you to accept a licence, accept it with the same account.
- Cloudflare: **no account or login needed** for Quick Tunnel.
- Sessions last 12 h; 5 wrong passwords locks the client out for 5 minutes. Rotate the password by editing the secret and re-running Step 4+.
