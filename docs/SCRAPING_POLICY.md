# Scraping and USB policy

Only USB and GamingCloud are visible ROM libraries. LOCAL remains an internal compatibility identifier, not a ROM source. Existing technical storage and historical session recovery are preserved.

Only MASTER may scrape. ScreenScraper is preferred; TheGamesDB is a planned fallback. Provider credentials remain local to MASTER. Until authoritative role detection is integrated, the existing frontend scraper token is not issued on any device. This is a temporary fail-closed gate, not a completed MASTER implementation.

CLIENT USB metadata is imported from native EmulationStation gamelist.xml and relative image paths; external tools may prepare it. No proprietary manifest or Internet dependency. Existing USB identity and save mechanisms remain unchanged. Cross-distribution compatibility and regression tests remain pending.
