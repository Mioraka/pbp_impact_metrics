# Volume recovery checkpoints

[Collection status](STATUS.md) · [Recovery workflow](../../.github/workflows/continue-on-off-volume.yml) · [League status](../league_volume/status.json)

Two jobs share the response cache. Preserve it when cleaning a checkout.

| Job | Input | Progress | Output |
| --- | --- | --- | --- |
| Original tracked sample | Frozen `input.csv` with 566 source rows and 379 team-seasons | `cache/progress.json` and `status.json` | `data/player_on_off_volume.csv` at collection time |
| League-wide collection | `data/league_team_seasons.json` with 806 team-seasons | `state/league_volume/status.json` | `data/league_player_on_off_volume_raw.csv` |

Each regular-season team has six cached stats per season. They are OffPoss, DefPoss, FGA, FTA, OpponentFGA and OpponentFTA. Minutes come from response metadata. Two- and three-point attempt rates use the master’s rounded 3PAr shares. The seed is a recovery copy for the original sample.

Both historical collections finished. The daily master uses a separate temporary cache and replaces the current season in the tracked volume CSV. Its player list can grow independently of the frozen input. Keep the original input stable when resuming an interrupted collection.

For recovery, check the corresponding status file and use **Run workflow** in Actions. Neither job has a cron schedule. A running job checkpoints every ten batches and can dispatch a continuation. The tracked collector stops before rejoining when complete and its output exists. To rebuild a join from existing inputs, use the isolated check in [the repository guide](../../README.md) first.
