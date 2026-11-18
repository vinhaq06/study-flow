# MVP: Personal Study Tool

## 1. Goal
A personal desktop study tool that keeps exam deadlines visible and makes daily
revision a habit. It combines an exam countdown, a daily motivational quote, and
spaced-repetition flashcards (SM-2) in one place, so students don't have to switch between
a calendar, Anki, and paper notes. Later phases add AI features: generating cards
from PDF slides and a tutor chat for asking questions without leaving the app.

## 2. Technical decisions
- Stack: Streamlit + SQLite
- LLM: Gemini Flash (free tier), all calls go through the `ai/` module
  (`generate_cards(text)` for card generation, `chat(history, context)` for the tutor)
- UI language: Vietnamese, keeping technical terms in English
- Platform: desktop only (no mobile app planned)

## 3. MVP scope
- [ ] Countdown for multiple exams
- [ ] Daily quote
- [ ] Manual flashcards + SM-2 spaced repetition

## 4. Out of scope (for later)
- Card generation from PDF slides
- AI tutor chat (ask questions about course material, turn answers into flashcards)
- Statistics and streaks
- Notifications
- Mobile app

## 5. Definition of done
Use it for real studying for 3 days in a row without opening Anki or paper notes.

## 6. Wireframes

```text
HOME                          STUDY                         CREATE CARD
                              [Exam: ▼]   12 cards left     [Deck ▼]
[Exam A: 5d 3h left]          ┌────────────────────┐        [Front ________]
[Exam B: 12d left]            │  Question          │        [Back  ________]
[Cards due today: 12]         └────────────────────┘        [Save]
[Study now]                   [Show answer]
                              [Again][Hard][Good][Easy]
                              [Quote of the day]  
```

## 7. Decisions
- [x] One exam has multiple decks (e.g. one deck per chapter or per slide file).
      Decks may have no exam (exam_id is nullable).
- [x] Countdown shows days and hours, and changes color when under 7 days.
- [x] Card type: front/back only for the MVP. Cloze and multiple choice later.
- [x] Single user, no login.