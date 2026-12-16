# Reviewing chat quality

Use **Helpful** or **Needs work** below a chat response. Negative feedback offers categories such as incomplete answers and contradictions. A vote is attached to the original assistant message. Users can replace a vote or undo it. Rating a reply costs no credits.

## Checking past events

In Account settings, choose **Check past events**, then send the prefilled request. The app uses the recorded adult profile’s existing Vimshottari periods. It selects up to three non-overlapping completed periods with major and subperiod lords connected to the subject. It checks work, residence and education without consulting previously reported events. The normal chat charge applies when it produces a new set. It reuses that set for the same chart in the current conversation.

The user can submit final responses once per set. These checks are exploratory. They cannot establish a birth time or measure future prediction accuracy. They stay in the conversation and disappear if the user deletes that conversation.

## Measuring future outcomes

Open **Forecast outcomes** in Account settings for the active profile. Record results after an issued window ends. A positive report requires an event date so the server can check whether it fell inside the window. Only eligible prospective forecasts count toward the score. Partial, pending and uncertain results stay separate. Users may opt in to follow-up questions.

## Monitoring generation

An administrator can read `GET /api/admin/response-quality`. The sample covers the latest 1,000 retained text and explanation replies. Negative reasons come from a fixed category list. Free-text comments count as Other. The response contains aggregates only.

- Attempts include retries and rewrites. Compare failed attempts and status counts with total attempts for that provider. Mean latency is per attempt.
- Delivered counts group replies by their saved provider label. A computed forecast may have a model-written qualification. Older records can lack provider or attempt metadata.
- Verification and incomplete-answer checks count interventions. They can occur more than once on a turn.
- Feedback counts measure user reactions. Use the forecast scorecard for reported outcomes.

With four-pillar chat configured and a local book index available, follow-up explanations reuse the saved analysis. A book passage can inform interpretation. It cannot change the recorded result. See the README for the index setup and deployment limits.

## Administrator report

Use **Reading quality** in Account settings. The response report samples up to 1,000 recent replies. P50 and P95 use replies with recorded total time. Purpose counts measure attempts and can exceed the number of replies. The forecast report counts recorded decisions from the last 90 days. Abstention categories can overlap. Pending, expired and unreported outcomes stay separate from recorded responses.

For a controlled comparison, freeze a set of fictional charts and questions before generating any answers. Run the same inputs in four configurations, adding books, palm and numerology in sequence after the chart-only baseline. Capture the same decision digest fields for each mode. Shuffle answers and give reviewers opaque identifiers. Ask them to grade whether each answer is factual, complete, relevant, specific and supported by its evidence. Join the blinded ratings with the mode manifest and run `python backend/scripts/compare_reading_quality.py ratings.json`. The script reports paired cases only and flags any changed forecast decision. Use the separate prospective outcome process for event prediction evaluation.

Test recovery with a fake SMTP transport during development. For a production test use a controlled inbox, validate delivery and complete a reset. Recovery requires the existing SMTP host, port, sender and optional authentication settings. The application never logs reset links or recipients.
