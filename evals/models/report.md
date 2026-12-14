# Model comparison

Speed and memory: the same real prompts (the baseline's), thinking off, one cold load per model. Prefill is prompt tokens over the wait for the first token; writing is the tokens after the first over their time.

| model | engine | memory GB | cold load s | prompt tokens | first token s | prefill tok/s | writing tok/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.8:27b | mlx | 19.8 | 4.1 | 1590–4088 | 50.8 | 68.3 | 13.2 |
| qwen3.6:35b-a3b | mlx | 23.9 | 5.9 | 1590–4088 | 5.9 | 553.1 | 58.6 |
| ornith:35b | llamacpp | 21.5 | 6.6 | 1590–4088 | 3.8 | 867.9 | 42.0 |
| flint:40b | mlx | 23.2 | 5.6 | 1414–3308 | 5.5 | 566.1 | 74.5 |

## Keywords role

Questions with an article source: does the model give usable keywords, and does the Kiwix full-text search then return the article found by hand?

| model | questions | valid keywords | article found | median s |
| --- | --- | --- | --- | --- |
| qwen3.8:27b | 17 | 1.00 | 0.53 | 1.9 |
| qwen3.6:35b-a3b | 17 | 1.00 | 0.47 | 0.4 |
| ornith:35b | 17 | 1.00 | 0.53 | 0.7 |
| flint:40b | 17 | 1.00 | 0.41 | 0.3 |
