# How we work

1. Choose a story in Jira, put your name on it and move it to In Progress.
2. Make a branch with its number: `git switch -c RB-03-double-booking`.
3. Save small steps from your own GitHub account. Start the message with the story: `RB-03 Check dates again at confirmation`.
4. Run `python -m pytest` before you push.
5. Open a pull request. Another member reads it, then merges it.
6. Move the story to Done and write a short update in `#updates` on Slack.
