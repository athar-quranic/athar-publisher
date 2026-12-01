# athar-publisher
Personal auto-publisher for the Athar YouTube channel. Run the "Publish to Athar channel" workflow from the Actions tab. Secrets: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (Actions secrets, never committed).

Quota facts (Google docs, Nov 2, 2026 revision): videos.insert costs 1 unit from its own bucket of 100 calls/day; unverified API projects are no longer restricted to private uploads. The tool's 6/day cap is a voluntary local limit. Visibility is always set explicitly; the script fails closed if unset, and confirms the real visibility after upload before calling a video published.
