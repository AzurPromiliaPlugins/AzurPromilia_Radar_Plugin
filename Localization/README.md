# Interface languages and game terminology

Choose **Language** in Azur Promilia Packet Parser or the standalone Kibo Tracker, then reopen the application. Both read the same preference. The parser passes the active language to Radar and the DPS overlay when it starts a capture or replay. The first desktop launch uses the Windows interface language where supported. For command-line replay, set `AZUR_PROMILIA_LANGUAGE` to a language code to override the default English interface and plugin labels. The variable also overrides the saved desktop preference.

| Project code | Game service | Evidence |
| --- | --- | --- |
| `zh-CN` | Released in mainland China and announced for Southeast Asia | [Mainland App Store listing](https://apps.apple.com/cn/app/id6754017631), [PlayPark FAQ](https://azurpromilia.playpark.com/en/faq/) |
| `zh-TW` | Released in Taiwan, Hong Kong, and Macao | [JIMI launch FAQ](https://azurpromilia.jimi-global.com/home/news/detail/912424101560324096), [Taiwan App Store listing](https://apps.apple.com/tw/app/id6789139052?platform=ipad) |
| `ja` | Released in Japan | [Yostar launch FAQ](https://azurpromilia.jp/news/5190), [Japanese App Store listing](https://apps.apple.com/jp/app/id6787982572) |
| `ko` | Released in South Korea | [Nexon App Store listing](https://apps.apple.com/kr/app/id6754899430) |
| `en`, `th`, `id`, `vi` | English, Thai, Indonesian, and Vietnamese announced for Southeast Asia | [PlayPark FAQ](https://azurpromilia.playpark.com/en/faq/), [SEA announcement](https://azurpromilia.playpark.com/en/news/sea-official-announcement/) |

The Windows launcher, Radar, DPS overlay and Kibo Tracker ship project translations in all eight languages. The available client extracts cover mainland Simplified Chinese (resource `3292500`) and Japanese (resource `3075915`). The standalone gate diagnostic, command-line help, raw packet fields, and machine-readable diagnostic events use their existing technical vocabulary. [Pinned client table export](https://github.com/X-Zero-L/AzurPromiliaData/tree/33c71b4ba89bba5be3de0723489f2b0fc0ae3e29)

## Radar labels

| Radar label | Mainland client | Japanese client | Client evidence |
| --- | --- | --- | --- |
| Astraxiom | 星律 | 星の律動 | `world_filter_mark` 9805 and `world_item` 800170, whose prefab uses `astraxiom` |
| Special Kibo | 特殊奇波 | レアなキボ | `world_filter` 92 |
| Kibo egg | 奇波蛋 | キボのタマゴ | `world_filter` 91 |
| Exploration challenge | 探索挑战 | 探索チャレンジ | `world_filter` 22 and 23 |
| Mount trial | 坐骑挑战 | マウントの試練 | `words.puzzle_interact_14` |
| Kibo puzzle | 奇波解谜 | キボの謎解き | `words.ui_option_pad_desc_petpuzzle` |
| Wumi puzzle | 乌咪 | ウミィ | `world_filter` 25 and `world_spawner` 6021230 |
| Dulu Run | 嘟噜快跑 | ドゥルラン | `words.puzzle_chasedroll_name` and the linked Dulu activity spawner |
| Sozanka's Ladder | 祖赞卡之梯 | ソザンカのはしご | `words.puzzle_jenga_common_back` and totem spawner 6040970 |
| Singing spirit challenge | 歌唱息灵 | 歌うアウラ | `world_spawner` 6021180 |

**Sacred chest timing challenge** uses the named chest from `world_spawner` 50040. **Barrel bowling challenge** follows the target described in `words.transform_into_kibo_bowling_num`. Other descriptions follow the linked props, objectives or mechanics. English activity labels are project renderings of the cited evidence. Exact wording for most activities in Traditional Chinese, Korean, Thai, Indonesian, and Vietnamese still needs regional client text.

## Combat names

The DPS plugin indexes character, Kibo, enemy and action names by client ID in the available mainland and Japanese tables. Its smaller publisher glossary adds verified regional spellings for selected names, including Anais, Cathbelle, Staray, and Cabbird. Entries without a regional name use the mainland client text. The meter keeps names supplied by players. [PlayPark English](https://azurpromilia.playpark.com/en/), [Thai](https://azurpromilia.playpark.com/th/), [Indonesian](https://azurpromilia.playpark.com/id/), [Vietnamese](https://azurpromilia.playpark.com/vi/), [Nexon](https://azurpromilia.nexon.com/main), [JIMI launch FAQ](https://azurpromilia.jimi-global.com/home/news/detail/912424101560324096)

Each application or plugin embeds its own `interface.tsv`. The first column holds the English text. Keep each numbered placeholder when editing another language. Radar's IDs, categories, icons and progress rules are independent of the label text. Refresh the combat indexes with `python -B AzurPromilia_Damage_Plugin/build_damage_catalog.py` and Radar's object data with `python -B AzurPromilia_Radar_Plugin/build_catalog.py`.
