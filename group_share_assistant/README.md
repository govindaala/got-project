# Facebook Group Share Assistant

A separate, static helper for sharing an existing Facebook Profile Live link to groups one at a time.

## Important Meta API limitation
Meta's official `GET /me/groups` reference says that `user_groups` is required to read all groups (groups created by the app are a narrower case), and explicitly states: **"You can't publish using this edge."** There is no supported official Graph API endpoint for publishing a user's post into arbitrary Facebook groups. See https://developers.facebook.com/docs/graph-api/reference/user/groups/

## What this helper does
- Takes a live URL, a message, and group URLs supplied by the user.
- Validates Facebook URLs and removes duplicates.
- Opens each group URL in sequence.
- Copies the prepared caption when the user requests it.
- Requires the user to review and press Facebook's own Post button.

## What it does not do
- Does not read Facebook cookies, passwords, session tokens, or access tokens.
- Does not scrape the user's membership list.
- Does not call undocumented/private Facebook endpoints.
- Does not auto-publish or bypass group rules/approval.
- Does not start, stop, or modify the running Live.

## Use
Open `index.html` in a browser, paste the current Live URL and group URLs (one per line), validate, then open each group and manually publish.
