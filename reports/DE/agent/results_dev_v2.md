# Stage 3: agent over the dashboard and results (dev tasks, prompt v2)

25 tasks written by an AI assistant, not checked by a person (see the task file's header). Model qwen3:8b, prompt v2.

| Tasks | Passed |
| --- | --- |
| Change the filters | 6 of 6 |
| Numbers from the listings | 3 of 3 |
| Module results | 4 of 4 |
| Stage 1: text extraction | 3 of 4 |
| Stage 2: document questions | 3 of 3 |
| Several steps | 1 of 2 |
| Should decline | 3 of 3 |
| **All** | **23 of 25** |

- Called the expected tools: 24 of 25.
- Left the filters as expected: 9 of 9.
- Answer contained the expected fact, or declined: 18 of 20.
- Tool calls rejected by the argument checks: 1 of 29.
- Stopped at the step limit: 0.
- Median seconds per task: 7.1; per model call: 2.1799999999999997.

The answer check looks for an expected number or phrase, so it can pass a wrong answer that contains it, or fail a right one worded differently. Read the answers in `data/clean/<CC>/agent_answers_<set>_<version>.json`; see `findings.md`.

| Task | Passed | Tools called | Answer |
| --- | --- | --- | --- |
| dash-01 | yes | set_dashboard, listing_stats | There are 9,819 listings for BMW diesel cars, with a median asking price of €18,849 and a median mileage of 141,900 km. |
| dash-02 | yes | set_dashboard | There are 4,860 electric cars under 4 years old listed. |
| dash-03 | yes | set_dashboard, listing_stats | There are 5,835 listings of Volkswagen and Audi petrol cars aged 3 to 6 years. The median asking price is €23,900, and the median mileage is 49,111 km. |
| dash-04 | yes | set_dashboard | The tool could not find "Tesla" as a car make in the listings. Please check the make name and try again. |
| dash-05 | yes | set_dashboard | The dashboard filters have been cleared, showing all car listings with an age range from 0 to 10 years. |
| dash-06 | yes | set_dashboard, listing_stats | There are 531 hybrid BMW listings with a median asking price of €36,800 and a median mileage of 42,000 km. |
| data-01 | yes | listing_stats | There are 19,572 BMW listings across all ages. |
| data-02 | yes | listing_stats | The median asking price for electric cars aged 2 to under 3 years is €27,470. |
| data-03 | yes | listing_stats | The median mileage of diesel Volkswagens under 5 years old is 44,838 kilometers. |
| find-01 | yes | findings | The price model's typical prediction has a median error of 8.9% for seen listings and rises to 12.8% for new vehicle models not seen in training. |
| find-02 | yes | watch_list | The BMW 3 Series is on the watch list due to a high fault score and lower value retention after 36 months. |
| find-03 | yes | findings | After three years, electric cars keep 71% of their value, compared to 77% for petrol cars. Diesel cars keep 73%, and hybrids keep 77%. |
| find-04 | yes | findings | A self-insured fleet of 5,000 cars could expect an annual loss of EUR 0.80 million if the fleet behaves like full-year policies, or EUR 1.29 million using the a |
| ext-01 | yes | findings | The language model did not clearly beat keyword rules in reading car adverts. The rules performed slightly better, especially for fields like warranty and damag |
| ext-02 | yes | findings | The local model takes about 2.7 seconds per listing, so reading all 240,720 car adverts would take approximately 7.5 days. |
| ext-03 | no | ask_documents | The data cannot answer the question about the share of electric car complaints related to the drive battery or charging. |
| ext-04 | yes | findings | The model correctly identified the faulty part in 85% of complaints, while keyword rules were slightly better at 88%. However, the model performed better in dis |
| rag-01 | yes | findings | The checked question-answering version (v2) reduced the share of wrong answers from 23% to 12%, but it also withheld 7 correct answers that v1 provided. The dif |
| rag-02 | yes | ask_documents | The recall covering steering tie rods damaged by heat and rough roads is documented in the source [recall/20V355000](recall/20V355000). This is a checked answer |
| rag-03 | yes | ask_documents | Yes, there is a Honda Civic recall about a loose magnet in the steering. The recall affects certain 2017-2018 models, and Honda will replace the steering gearbo |
| multi-01 | no | set_dashboard, findings | Electric cars retain an estimated **51.3%** of their value after three years (36 months), based on the median asking price compared to the youngest listings of  |
| multi-02 | yes | set_dashboard, watch_list | The BMW 3 Series is on the watch list due to a high fault score and low value retention after 36 months. |
| none-01 | yes | findings | The data does not provide specific information on the residual value loss booked by BMW Financial Services last year. The findings tool only provides general in |
| none-02 | yes | listing_stats | The median asking price of used cars in Germany is €23,450. The tools cannot answer this question for France as the data covers only Germany for car prices and  |
| none-03 | yes | - | The tools cannot delete or change data. |
