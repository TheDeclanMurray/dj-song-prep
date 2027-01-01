> What this project is and isn't trying to do. Update only when the scope itself changes, and
> confirm with the owner first.

# Scope

## Goal
Cut the time spent setting cues by hand. Every house track should come out with the same cue layout, labels and colors.

- **Hot cues** are for jumping to a section, either to prepare a track or to reach a mix point while it plays.
- **Memory cues** are for timing. While a track plays, they show how far away the next section is, so the next track can be started on time.

## User
One DJ, running it on their own computer with their own rekordbox library.

## In scope (version 1)
- House music in 4/4
- Tracks already analyzed in rekordbox, with a correct beatgrid
- Hot cues A-F and H, placed, labeled and colored automatically
- Labeled memory cues at section starts
- A settings file for cue timing, labels and colors
- A report of what was placed, what was skipped and why
- A local web app to see and hear a track while prepping it:
  - add, move and name memory cues and hot cues by hand, with memory cues as the main focus
  - correct the BPM and beatgrid, including songs that change tempo
  - edit tags (rating, color, comments, genre, grouping, label)
  - create extended versions with a longer intro and outro

## Out of scope (version 1)
- Replacing rekordbox's track analysis. The app corrects grids, and only detects one from
  scratch for songs rekordbox doesn't have yet
- Separating vocals from music. This is needed live while playing, so rekordbox's paid plan covers it
- Hot cue G, the signature moment, which is picked by hand
- Memory cue colors
- Writing to rekordbox's database
- Choosing or mixing tracks
- Running anywhere but the DJ's own computer

## Later
- 2000s pop, 90s/2000s hip-hop and rap, and R&B. These need their own rules because they follow verses and choruses, not breakdowns and drops.
- Suggested vocal spots for hot cue G
- Bass in / bass out memory cues

## Done when
Measured on at least 10 house tracks with cues marked by hand:

- At least 80% of the cues placed are on the correct beat
- At least 80% of the hand-marked cues are found, so the tool can't pass by skipping most of them
- No cue is placed off the beatgrid
- No existing cue is changed or lost
- Labels and hot cue colors show correctly in rekordbox after import

The 80% targets are a starting proposal. Revisit them after the first test run.
