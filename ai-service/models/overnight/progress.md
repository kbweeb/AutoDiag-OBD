# Overnight training

Updated 11:47, stops by 07:00. Training pool: 300,000 simulated cars.

## Current best model (live in the API)

- Root-cause accuracy on held-out test cars: **97.39%** (top-3 99.36%, macro-F1 0.976)
- Healthy cars wrongly flagged: 1.78%; faults missed: 1.23%
- Onset error (median): 9.19 days; time-to-critical error: 3.62 days
- Speed: 28.55 ms per car (1 CPU thread); size 6.62 MB
- Settings: `{"learning_rate": 0.12, "max_leaf_nodes": 31, "min_samples_leaf": 50, "l2_regularization": 3.0, "max_features": 1.0}`

## Candidates tried

| time | pool | settings | val acc | ms/car | MB | fit s | kept |
|---|---|---|---|---|---|---|---|
| 00:22:36 | 50,000 | `{}` | 0.9644 | 13.7 | 3.0 | 92 | yes |
| 00:23:54 | 50,000 | `{"l2_regularization": 0.5, "learning_rate": 0.08, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 100}` | 0.9639 | 16.0 | 2.4 | 76 |  |
| 00:25:27 | 50,000 | `{"l2_regularization": 1.0, "learning_rate": 0.08, "max_features": 1.0, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9640 | 17.1 | 2.9 | 91 |  |
| 00:27:03 | 50,000 | `{"l2_regularization": 1.0, "learning_rate": 0.08, "max_features": 0.8, "max_leaf_nodes": 63, "min_samples_leaf": 100}` | 0.9643 | 12.3 | 3.6 | 94 |  |
| 00:31:17 | 100,000 | `{}` | 0.9677 | 15.0 | 3.7 | 162 | yes |
| 00:34:53 | 100,000 | `{"l2_regularization": 3.0, "learning_rate": 0.08, "max_features": 1.0, "max_leaf_nodes": 63, "min_samples_leaf": 20}` | 0.9672 | 14.7 | 6.6 | 214 |  |
| 00:38:22 | 100,000 | `{"l2_regularization": 0.5, "learning_rate": 0.05, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 100}` | 0.9672 | 21.8 | 4.7 | 207 |  |
| 00:40:37 | 100,000 | `{"l2_regularization": 3.0, "learning_rate": 0.12, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9665 | 13.0 | 3.0 | 133 |  |
| 00:48:31 | 200,000 | `{}` | 0.9701 | 19.2 | 4.5 | 327 | yes |
| 00:56:56 | 200,000 | `{"l2_regularization": 1.0, "learning_rate": 0.05, "max_features": 1.0, "max_leaf_nodes": 63, "min_samples_leaf": 100}` | 0.9699 | 23.2 | 9.6 | 502 |  |
| 01:01:03 | 200,000 | `{"l2_regularization": 0.5, "learning_rate": 0.12, "max_features": 0.5, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9708 | 15.0 | 3.5 | 244 | yes |
| 01:07:02 | 200,000 | `{"l2_regularization": 1.0, "learning_rate": 0.08, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9703 | 23.1 | 4.9 | 357 |  |
| 01:17:25 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.12, "max_features": 0.5, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9696 | 18.7 | 4.4 | 430 |  |
| 01:25:58 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.08, "max_features": 0.8, "max_leaf_nodes": 63, "min_samples_leaf": 50}` | 0.9705 | 23.8 | 7.6 | 510 |  |
| 01:38:42 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.05, "max_features": 1.0, "max_leaf_nodes": 127, "min_samples_leaf": 50}` | 0.9709 | 19.9 | 15.9 | 760 |  |
| 01:47:12 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.08, "max_features": 0.5, "max_leaf_nodes": 127, "min_samples_leaf": 20}` | 0.9708 | 13.7 | 11.6 | 508 |  |
| 02:01:18 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.05, "max_features": 0.8, "max_leaf_nodes": 63, "min_samples_leaf": 100}` | 0.9707 | 28.1 | 11.9 | 843 |  |
| 02:08:56 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.12, "max_features": 1.0, "max_leaf_nodes": 127, "min_samples_leaf": 50}` | 0.9708 | 11.6 | 9.2 | 456 |  |
| 02:21:40 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.05, "max_features": 0.8, "max_leaf_nodes": 127, "min_samples_leaf": 20}` | 0.9708 | 21.3 | 16.6 | 761 |  |
| 02:29:24 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.12, "max_features": 1.0, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9715 | 19.1 | 4.5 | 461 | yes |
| 02:40:45 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.05, "max_features": 0.5, "max_leaf_nodes": 127, "min_samples_leaf": 20}` | 0.9713 | 19.1 | 15.7 | 678 |  |
| 02:54:06 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.05, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9717 | 34.1 | 8.1 | 797 |  |
| 03:05:44 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.08, "max_features": 1.0, "max_leaf_nodes": 127, "min_samples_leaf": 100}` | 0.9709 | 14.6 | 10.9 | 543 |  |
| 03:21:20 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.05, "max_features": 0.8, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9723 | 37.8 | 9.1 | 931 |  |
| 03:34:21 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.05, "max_features": 0.5, "max_leaf_nodes": 127, "min_samples_leaf": 50}` | 0.9709 | 21.9 | 17.1 | 777 |  |
| 03:45:49 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.08, "max_features": 0.5, "max_leaf_nodes": 31, "min_samples_leaf": 100}` | 0.9716 | 28.4 | 6.7 | 685 |  |
| 03:59:00 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.05, "max_features": 0.5, "max_leaf_nodes": 31, "min_samples_leaf": 20}` | 0.9705 | 36.7 | 8.2 | 787 |  |
| 04:04:54 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.12, "max_features": 0.8, "max_leaf_nodes": 63, "min_samples_leaf": 50}` | 0.9695 | 11.7 | 5.3 | 352 |  |
| 04:11:44 | 300,000 | `{"l2_regularization": 1.0, "learning_rate": 0.12, "max_features": 1.0, "max_leaf_nodes": 127, "min_samples_leaf": 20}` | 0.9701 | 11.0 | 8.7 | 409 |  |
| 04:23:26 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.05, "max_features": 1.0, "max_leaf_nodes": 127, "min_samples_leaf": 20}` | 0.9712 | 19.0 | 15.4 | 699 |  |
| 04:34:07 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.08, "max_features": 0.8, "max_leaf_nodes": 127, "min_samples_leaf": 50}` | 0.9707 | 16.1 | 13.0 | 638 |  |
| 04:47:35 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.05, "max_features": 0.5, "max_leaf_nodes": 127, "min_samples_leaf": 50}` | 0.9713 | 22.8 | 17.4 | 804 |  |
| 04:55:33 | 300,000 | `{"l2_regularization": 0.5, "learning_rate": 0.08, "max_features": 1.0, "max_leaf_nodes": 63, "min_samples_leaf": 20}` | 0.9708 | 15.6 | 7.3 | 476 |  |
| 05:42:06 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.08, "max_features": 0.5, "max_leaf_nodes": 127, "min_samples_leaf": 100}` | 0.9701 | 15.5 | 12.3 | 2791 |  |
| 11:47:56 | 300,000 | `{"l2_regularization": 3.0, "learning_rate": 0.08, "max_features": 1.0, "max_leaf_nodes": 31, "min_samples_leaf": 50}` | 0.9707 | 35.3 | 6.2 | 21946 |  |
