# To do later

Agreed, not built yet.

- Map search for trips.
- Follow hosts.
- Waitlist that offers a freed seat to the next person automatically.
- Block releases when CI fails (today: check the run by hand).
- Complete the API schema: some endpoints are missing from Swagger.
- Link Google accounts by their Google id instead of the email address alone.

## Serving the frontend from a CDN (to discuss, not started)

The server only hands out static files; the browser does the rendering.

- A (preferred): CloudFront in front of the current nginx. Long cache for `/assets/`,
  none for `index.html` and the service worker; pass the crawler user agent through
  for `/treks/*`; try on a spare subdomain before moving DNS.
- B: upload only `/assets/` to S3 per release (`VITE_PUBLIC_BASE_URL`), CORS on
  CloudFront, keep old files, change the deploy repo.
- C: whole site on S3 + CloudFront: not worth it at this size.

Open: which option, who hosts DNS, who creates the distribution.
