-- =============================================================================
-- MBWW Watch Tracker — Brand Seed Data
-- Safe to re-run: uses ON CONFLICT (slug) DO NOTHING
-- active=TRUE  → scraper exists and is wired into the pipeline
-- active=FALSE → brand tracked for future scraper development
-- =============================================================================

INSERT INTO brands (name, slug, website_url, shopify, active) VALUES

  -- -------------------------------------------------------------------------
  -- Active brands (scrapers exist)
  -- -------------------------------------------------------------------------
  ('Farer',              'farer',              'https://farer.co.uk',               TRUE,  TRUE),
  ('Traska',             'traska',             'https://traskawatch.com',            TRUE,  TRUE),
  ('Baltic',             'baltic',             'https://balticwatches.com',          TRUE,  TRUE),
  ('Lorier',             'lorier',             'https://lorierwatch.com',            TRUE,  TRUE),
  ('Nodus',              'nodus',              'https://noduswatches.com',           TRUE,  TRUE),
  ('Vaer',               'vaer',               'https://vaerwatches.com',            TRUE,  TRUE),
  ('Monta',              'monta',              'https://montawatches.com',           TRUE,  TRUE),
  ('Halios',             'halios',             'https://halioswatches.com',          TRUE,  TRUE),
  ('Venezianico',        'venezianico',        'https://venezianicowatch.com',       TRUE,  TRUE),
  ('Unimatic',           'unimatic',           'https://unimaticwatches.com',        TRUE,  TRUE),
  ('BOLDR Supply Co.',   'boldr',              'https://boldrsupply.co',             TRUE,  TRUE),
  ('Zelos',              'zelos',              'https://zeloswatches.com',           TRUE,  TRUE),
  ('Brew Watch Co.',     'brew',               'https://brewwatchco.com',            TRUE,  TRUE),
  ('Studio Underd0g',    'studiounderd0g',     'https://studiounderd0g.com',         TRUE,  TRUE),
  ('RZE',                'rze',                'https://rzewatch.com',               TRUE,  TRUE),
  ('Dan Henry',          'danhenry',           'https://danhenrywatches.com',        TRUE,  TRUE),
  ('Serica',             'serica',             'https://sericawatches.com',          TRUE,  TRUE),
  ('Isotope',            'isotope',            'https://isotopewatch.co.uk',         TRUE,  TRUE),
  ('AnOrdain',           'anordain',           'https://anordain.com',               TRUE,  TRUE),
  ('Autodromo',          'autodromo',          'https://autodromo.com',              TRUE,  TRUE),
  ('Fears',              'fears',              'https://fearswatches.com',           TRUE,  TRUE),
  ('Christopher Ward',   'christopher-ward',   'https://www.christopherward.com',    TRUE,  TRUE),
  ('Formex',             'formex',             'https://formex.ch',                  TRUE,  TRUE),
  ('EZA',                'eza',                'https://www.ezawatches.com',         TRUE,  TRUE),
  ('Aevig',              'aevig',              'https://aevig.com',                  TRUE,  TRUE),
  ('Seaholm',            'seaholm',            'https://seaholmwatches.com',         TRUE,  TRUE),
  ('Code41',             'code41',             'https://code41.ch',                  TRUE,  TRUE),

  -- -------------------------------------------------------------------------
  -- UK / Ireland independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Pinion',                  'pinion',                  'https://pinionwatches.com',           TRUE,  FALSE),
  ('Schofield',               'schofield',               'https://schofieldwatch.com',           FALSE, FALSE),
  ('William Wood Watches',    'william-wood',            'https://williamwoodwatches.com',       TRUE,  FALSE),
  ('Vapaus',                  'vapaus',                  'https://vapauswatches.com',            TRUE,  FALSE),
  ('Duckworth Prestex',       'duckworth-prestex',       'https://duckworthprestex.com',         FALSE, FALSE),
  ('Vertex',                  'vertex',                  'https://vertexlondon.com',             FALSE, FALSE),
  ('Manchester Watch Works',  'manchester-watch-works',  'https://manchesterwatchworks.com',     FALSE, FALSE),
  ('Nomadic',                 'nomadic',                 'https://nomadicwatchco.com',           TRUE,  FALSE),
  ('Beaucroft',               'beaucroft',               'https://beaucroft.co.uk',              FALSE, FALSE),
  ('Kollokium',               'kollokium',               'https://kollokium.com',                FALSE, FALSE),
  ('Anoma',                   'anoma',                   'https://anomawatches.com',             FALSE, FALSE),
  ('Paulin',                  'paulin',                  'https://paulinwatches.com',            TRUE,  FALSE),

  -- -------------------------------------------------------------------------
  -- French independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Furlan Marri',            'furlan-marri',            'https://furlanmarri.com',              TRUE,  FALSE),
  ('SYE',                     'sye',                     'https://syewatches.com',               TRUE,  FALSE),
  ('Yema',                    'yema',                    'https://yema.com',                     FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- German / Swiss independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Archimede',               'archimede',               'https://archimede.com',                FALSE, FALSE),
  ('Damasko',                 'damasko',                 'https://damasko.de',                   FALSE, FALSE),
  ('Stowa',                   'stowa',                   'https://stowa.de',                     FALSE, FALSE),
  ('Sinn',                    'sinn',                    'https://sinn.de',                      FALSE, FALSE),
  ('Mühle Glashütte',         'muhle-glashutte',         'https://muehle-glashuette.de',         FALSE, FALSE),
  ('Dufa',                    'dufa',                    'https://dufa.eu',                      FALSE, FALSE),
  ('Steinhart',               'steinhart',               'https://steinhart-watches.com',        TRUE,  FALSE),
  ('Circula',                 'circula',                 'https://circula-watches.com',           TRUE,  FALSE),
  ('Squale',                  'squale',                  'https://squale.ch',                    FALSE, FALSE),
  ('Horage',                  'horage',                  'https://horage.com',                   FALSE, FALSE),
  ('Revue Thommen',           'revue-thommen',           'https://revue-thommen.ch',             FALSE, FALSE),
  ('Nomos Glashütte',         'nomos',                   'https://nomos-glashuette.com',         FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Scandinavian independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Bravur',                  'bravur',                  'https://bravurwatches.com',            TRUE,  FALSE),
  ('Sjöö Sandström',          'sjoo-sandstrom',          'https://sjoosandstrom.se',             FALSE, FALSE),
  ('Straum',                  'straum',                  'https://straumwatches.com',            TRUE,  FALSE),
  ('Halda Watch Co.',         'halda',                   'https://haldawatch.com',               FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Other European independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Maen',                    'maen',                    'https://maenwatches.com',              TRUE,  FALSE),
  ('Nezumi',                  'nezumi',                  'https://nezumistudios.com',            TRUE,  FALSE),
  ('Out of Order',            'out-of-order',            'https://outoforderwatch.com',          TRUE,  FALSE),
  ('Meia Lua',                'meia-lua',                'https://meialuawatches.com',           FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- US independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Prometheus',              'prometheus',              'https://prometheuswatch.com',          FALSE, FALSE),
  ('Marnaut',                 'marnaut',                 'https://marnaut.com',                  FALSE, FALSE),
  ('Weiss Watch Company',     'weiss',                   'https://weisswatchcompany.com',        TRUE,  FALSE),
  ('RGM Watch Co.',           'rgm',                     'https://rgmwatches.com',               FALSE, FALSE),
  ('Oak & Oscar',             'oak-and-oscar',           'https://oakandoscar.com',              TRUE,  FALSE),
  ('Egard Watch Co.',         'egard',                   'https://egardwatches.com',             TRUE,  FALSE),
  ('Hemel',                   'hemel',                   'https://hemelwatches.com',             TRUE,  FALSE),
  ('Lüm-Tec',                 'lum-tec',                 'https://lum-tec.com',                  FALSE, FALSE),
  ('Deep Blue',               'deep-blue',               'https://deepbluewatches.com',          TRUE,  FALSE),
  ('Xeric',                   'xeric',                   'https://xericwatches.com',             TRUE,  FALSE),
  ('Dryden Watch Co.',        'dryden',                  'https://drydenwatchco.com',            TRUE,  FALSE),
  ('Gruppo Gamma',            'gruppo-gamma',            'https://gruppogamma.com',              TRUE,  FALSE),
  ('HELM Watches',            'helm',                    'https://helmwatches.com',              TRUE,  FALSE),

  -- -------------------------------------------------------------------------
  -- Asian independents (no scraper yet)
  -- -------------------------------------------------------------------------
  ('Undone',                  'undone',                  'https://undone.com',                   TRUE,  FALSE),
  ('San Martin',              'san-martin',              'https://sanmartinwatch.com',           FALSE, FALSE),
  ('Kurono Tokyo',            'kurono',                  'https://kurono-tokyo.com',             FALSE, FALSE),
  ('Ming',                    'ming',                    'https://ming.watch',                   FALSE, FALSE),
  ('Atelier Wen',             'atelier-wen',             'https://atelierwen.com',               TRUE,  FALSE),
  ('Melbourne Watch Company', 'melbourne-watch',         'https://melbournewatchcompany.com.au', TRUE,  FALSE),
  ('Magrette',                'magrette',                'https://magrette.com',                 TRUE,  FALSE),
  ('Nordgreen',               'nordgreen',               'https://nordgreen.com',                TRUE,  FALSE),
  ('Itay Noy',                'itay-noy',                'https://itaynoy.com',                  FALSE, FALSE),
  ('Geckota',                 'geckota',                 'https://geckota.com',                  TRUE,  FALSE),
  ('Davosa',                  'davosa',                  'https://davosa-usa.com',               TRUE,  FALSE)

,

  -- -------------------------------------------------------------------------
  -- UK / Ireland — additional brands
  -- -------------------------------------------------------------------------
  ('Toledano & Chan',          'toledano-chan',       'https://toledanoandchan.com',          FALSE, FALSE),
  ('Trafford Watch Co.',       'trafford-watch',      'https://traffordwatchco.com',          FALSE, FALSE),
  ('Thomas Earnshaw',          'thomas-earnshaw',     'https://thomasearnshawtimepieces.com', FALSE, FALSE),
  ('Dennison Watch Company',   'dennison',            'https://dennisonwatchcompany.com',     FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- France — additional brands
  -- -------------------------------------------------------------------------
  ('Klokers',                  'klokers',             'https://klokers.com',                  FALSE, FALSE),
  ('Airain',                   'airain',              'https://airain.fr',                    FALSE, FALSE),
  ('Belvans',                  'belvans',             'https://belvans.com',                  FALSE, FALSE),
  ('Sartory Billard',          'sartory-billard',     'https://sartorybillard.com',           FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Germany — additional brands
  -- -------------------------------------------------------------------------
  ('Nauticfish',               'nauticfish',          'https://nauticfish.de',                FALSE, FALSE),
  ('Lang & Heyne',             'lang-heyne',          'https://lang-heyne.de',                FALSE, FALSE),
  ('Waldhoff',                 'waldhoff',            'https://waldhoff-watches.com',         FALSE, FALSE),
  ('Tourby Watches',           'tourby',              'https://tourby.com',                   FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Switzerland — additional brands
  -- -------------------------------------------------------------------------
  ('Heliograph',               'heliograph',          'https://heliograph-watch.com',         FALSE, FALSE),
  ('Berneron',                 'berneron',            'https://berneron.com',                 FALSE, FALSE),
  ('SWC',                      'swc',                 'https://swcwatches.com',               FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Scandinavia — additional brands
  -- -------------------------------------------------------------------------
  ('Tusenö',                   'tuseno',              'https://tuseno.se',                    FALSE, FALSE),
  ('Malm Watches',             'malm',                'https://malmwatches.com',              FALSE, FALSE),
  ('VEJRHØJ',                  'vejrhoj',             'https://vejrhoj.com',                  FALSE, FALSE),
  ('Draken',                   'draken',              'https://drakenwatches.com',            FALSE, FALSE),
  ('Tisell',                   'tisell',              'https://tisell.se',                    FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Europe — Other (additional brands)
  -- -------------------------------------------------------------------------
  ('Lebois & Co',              'lebois-co',           'https://leboisandco.com',              FALSE, FALSE),
  ('Vescari',                  'vescari',             'https://vescari.com',                  FALSE, FALSE),
  ('Terra Cielo Mare',         'terra-cielo-mare',    'https://terracielomere.com',           FALSE, FALSE),
  ('Echo/Neutra',              'echo-neutra',         'https://echoneutra.com',               FALSE, FALSE),
  ('Vratislavia',              'vratislavia',         'https://vratislavia.com',              FALSE, FALSE),
  ('JS Watch Co.',             'js-watch-co',         'https://jswatch.is',                   FALSE, FALSE),
  ('Awake',                    'awake',               'https://awakewatches.com',             FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- North America — additional brands (USA / Canada)
  -- -------------------------------------------------------------------------
  ('Towson Watch Company',     'towson-watch',        'https://towsonwatch.com',              FALSE, FALSE),
  ('Vortic Watch Company',     'vortic',              'https://vorticwatch.com',              FALSE, FALSE),
  ('Pelton',                   'pelton',              'https://peltonwatches.com',            FALSE, FALSE),
  ('Seals Watch Company',      'seals-watch',         'https://sealswatchcompany.com',        FALSE, FALSE),
  ('Dufrane',                  'dufrane',             'https://dufranewatches.com',           FALSE, FALSE),
  ('Astor & Banks',            'astor-banks',         'https://astorandbanks.com',            FALSE, FALSE),
  ('Mercer Watch Co.',         'mercer-watch',        'https://mercerwatchco.com',            FALSE, FALSE),
  ('Visitor Watch Co.',        'visitor-watch',       'https://visitorwatchco.com',           FALSE, FALSE),
  ('Raven',                    'raven',               'https://raven-watch.com',              FALSE, FALSE),
  ('Luci Watch Co.',           'luci-watch',          'https://luciwatchco.com',              FALSE, FALSE),
  ('Prevail Watches',          'prevail',             'https://prevailwatches.com',           FALSE, FALSE),
  ('Tsao Baltimore',           'tsao-baltimore',      'https://tsaobaltimore.com',            FALSE, FALSE),
  ('Islander',                 'islander',            'https://longislandwatch.com',          FALSE, FALSE),
  ('Santurce',                 'santurce',            'https://santurcewatches.com',          FALSE, FALSE),
  ('Redwood Watches',          'redwood-watches',     'https://redwoodwatches.ca',            FALSE, FALSE),
  ('Heron Watches',            'heron-watches',       'https://heronwatches.ca',              FALSE, FALSE),
  ('Imperial Watch Co.',       'imperial-watch',      'https://imperialwatchco.com',          FALSE, FALSE),
  ('Heritor',                  'heritor',             'https://heritorwatch.com',             FALSE, FALSE),
  ('Carpenter Watch Co.',      'carpenter-watch',     'https://carpenterwatchco.com',         FALSE, FALSE),
  ('Straton Watch Co.',        'straton',             'https://stratonwatchco.com',           FALSE, FALSE),
  ('Lew & Huey',               'lew-huey',            'https://lewandhuey.com',               FALSE, FALSE),
  ('Szanto',                   'szanto',              'https://szanto.com',                   FALSE, FALSE),
  ('Direnzo',                  'direnzo',             'https://direnzowatches.com',           FALSE, FALSE),

  -- -------------------------------------------------------------------------
  -- Asia — additional brands
  -- -------------------------------------------------------------------------
  ('Ventus',                   'ventus',              'https://ventuswatches.com',            FALSE, FALSE),
  ('Aquatico',                 'aquatico',            'https://aquaticowatches.com',          FALSE, FALSE),
  ('Obris Morgan',             'obris-morgan',        'https://obrismorgan.com',              FALSE, FALSE),
  ('Wancher',                  'wancher',             'https://wancherwatch.com',             FALSE, FALSE),
  ('Minase',                   'minase',              'https://minase-watches.com',           FALSE, FALSE),
  ('Otsuka Lotec',             'otsuka-lotec',        'https://otsukalotec.com',              FALSE, FALSE)

ON CONFLICT (slug) DO NOTHING;
