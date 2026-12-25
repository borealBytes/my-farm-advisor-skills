# AI Usage

AI tools were used as development support for this project to:

- review repository workflows and locate existing runtime data products;
- propose integration keys and dashboard information architecture;
- assist with Python implementation, exception handling, and test ideas;
- refine chart labels, missing-data behavior, and explanatory documentation.

The developer remains responsible for understanding and verifying the outputs.
Validation includes checking joins by `field_id`, preserving unavailable values
as nulls, exercising scoring and integration tests, testing the dashboard against
Illinois/Iowa/Nebraska coverage, and reviewing the dashboard's interpretations
against the source summaries. The soil index is explicitly disclosed as a
screening heuristic rather than an agronomic standard.
