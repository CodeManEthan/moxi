## Fix pass (hd-b30-f2)

Notes so far (09:22 UTC); the full section follows with the fix.

- Start: `92d2cec50` on `claude/cloud-build-hd-b30-f1-hd-b30-f2`. No merge.
- L237: four render tests written, test code only: the queue's lanes at
  `ui:modules/launcher/components/lanes`, the seat sheet at its top at `ui:box/edit-seat/pilot`,
  the Project palette open beside a lane's preset at `ui:box/project/proj-b`, and All agents with
  a queued launch beside one by hand at `ui:#agents?queued`. All four pass in Chromium.
- A render run of the launcher alone (`-m render --ui-shots`, fresh folder) shot all four pages:
  24 passed, 2 failed. Both failures are the older `ui` collisions (test_browser_title.py and
  test_browser_tools.py), which now have routes of their own (`#titles`, `#tools`). A second render
  run follows.

## Hand-in

state: left
left: the changed files' Chromium runs, the second render run, the code commit
