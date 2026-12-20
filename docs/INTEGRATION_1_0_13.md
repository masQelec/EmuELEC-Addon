# 1.0.13 integration checkpoint (candidate, not release)

Grouped corrections: always rebuild patched scraper objects; migrate userdata before configuring credentials; initialize base frontend configuration for production; validate shared artwork base directories; allow nested GBA paths through the existing descriptor-pinned USB broker.

Remaining release blockers: upstream source and historical main/GuiMenu/core objects audit; actual NG/NE builds; native theme lookup and controller settings; MASTER-only visible scraper UI, TheGamesDB, automatic queue and C13 Cloud editorial export; Cloud personal metadata; physical REMOTE_READ and recovery. No new engines or ports.

Do not deploy this checkpoint as a finished release. No regression execution or physical evidence yet. Existing recovery journal and game keys are unchanged. Reuse of historical non-scraper objects still requires provenance verification.

Cloud custom collections now share native session projection with USB, but persist separately in private data/collections/cloud.json. Missing catalog members are retained. USB persistence contract unchanged. Cloud favorites and play history remain pending; no regression tests executed.
