# Frontend path audit

Persistent profile: /storage/.kodi/userdata/addon_data/script.emuelec.masqelec/runtime/data, exposed by the verified DynamicUser StateDirectory alias /var/lib/masqelec_retro. Keep isolation and migration receipts. HOME, XDG_CONFIG_HOME and XDG_DATA_HOME use this profile. XDG_RUNTIME_DIR and XDG_CACHE_HOME are volatile. USB saves and native metadata stay on the admitted USB. Cloud catalog and image cache remain Cloud responsibilities.

Production systems are generated exclusively from admitted entries; legacy es_systems files remain untouched but are not merged. The native INI is initialized if absent. Existing INI files require inspection before migration. Scraper patch now uses the current .game marker and MASQELEC_CATALOG environment. A new frontend build is required; do not reuse old scraper objects.

Themes: two bundled XML themes exist under addon/bin/themes. Their relative background reference ../../resources/white.png must be verified against packaged resources and actual theme lookup before installing copies. User themes belong in data/themes. Native selector, theme fallback, download and asset compatibility are not yet verified.

Unresolved: pinned upstream C++ Paths/Settings/theme resolution and historical main/GuiMenu objects reside in Ubuntu lab inputs, not this repository. Audit source and actual binary there before claiming complete path coverage. Existing scraper credentials and recovery journal remain in their historical protected locations pending coordinated migration; never move an active journal. Cloud personal metadata and collections require stable-ID persistence. No physical or regression tests executed for this commit.
