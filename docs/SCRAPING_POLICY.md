# Scraping and USB policy

Only USB and GamingCloud are visible ROM libraries. LOCAL remains an internal compatibility identifier, not a ROM source. Existing technical storage and historical session recovery are preserved.

Only MASTER may scrape. ScreenScraper is preferred; TheGamesDB is a planned fallback. Provider credentials remain local to MASTER. The existing USB frontend scraper is gated by Cloud standalone role detection, using the trusted installed Cloud tree. Only an exact MASTER response permits provider access. Missing Cloud, offline USB mode, invalid identity or execution errors deny access. GamingCloud editorial scraping and MASTER settings are still pending.

CLIENT USB metadata is imported from native EmulationStation gamelist.xml and relative image paths; external tools may prepare it. No proprietary manifest or Internet dependency. Existing USB identity and save mechanisms remain unchanged. Cross-distribution compatibility and regression tests remain pending.
