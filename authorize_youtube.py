from google_auth_oauthlib.flow import InstalledAppFlow

# Full YouTube scope is required for Live Streaming API (broadcasts + streams).
# youtube.upload alone is not enough for liveBroadcasts / liveStreams.
SCOPES = ["https://www.googleapis.com/auth/youtube"]

if __name__ == "__main__":
    flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
    credentials = flow.run_local_server(
        host="localhost",
        port=0,
        prompt="consent",
        access_type="offline",
    )
    with open("token.json", "w", encoding="utf-8") as f:
        f.write(credentials.to_json())
    print("Created token.json. Add its full contents to GitHub secret YT_TOKEN_JSON.")
    print("Do not commit or share token.json.")