# Security Policy

FairHire AI processes candidate resumes and personal data, so please report security issues
privately rather than in a public issue.

## Reporting a vulnerability

1. Open a private report through **GitHub Security → Advisories → Report a vulnerability** on
   this repository, or e-mail the maintainer at `gunjankumarchoudhari@gmail.com`.
2. Include the affected endpoint or file, reproduction steps, and the impact you observed.
3. Please do not include real candidate data, API keys, or other secrets in the report.

I will acknowledge reports as soon as possible and coordinate a fix before any public disclosure.

## Scope notes

- This is a prototype: authentication is demo-only (e-mail sign-in with an HMAC bearer token), and
  the default `AUTH_SECRET` must be replaced before any shared or deployed use.
- Never commit `.env`, `data/`, uploaded resumes, databases, or API keys. The `.gitignore` already
  excludes them.
- Candidate e-mail delivery is simulated unless Gmail SMTP credentials are configured explicitly.
- For deployment, set a strong `AUTH_SECRET`, restrict `CORS_ORIGINS` to your real frontend origin,
  and serve the API over HTTPS.
