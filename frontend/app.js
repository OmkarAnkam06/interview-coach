"use strict";

const USE_MOCK = true;
const MOCK_QUESTIONS = [
  {
    question: "What’s the difference between an array and a linked list, and when might you choose one over the other?",
    feedback: "Nice start. You’ve identified the key trade-off between quick access and flexible insertion."
  },
  {
    question: "How would you check whether a list of numbers contains a pair that adds up to a target?",
    feedback: "Good use of a set. That gives you an efficient way to look up the complement as you go."
  },
  {
    question: "What would the time and space complexity of that approach be? Could you solve it using less extra space?",
    feedback: "You thought through the trade-off clearly. Remember to mention both time and space when you explain an approach."
  }
];

const MOCK_REPORT = {
  score: 78,
  verdict: "PASS",
  summary: "You’re building strong foundations.",
  description: "You explained your thinking clearly and chose a sensible approach. A little more practice with complexity analysis will help you feel even more confident.",
  strengths: [
    "You clearly explained the difference between arrays and linked lists.",
    "You used a set to find a pair efficiently, showing good problem-solving instincts.",
    "You talked through your reasoning instead of jumping straight to an answer."
  ],
  improvements: [
    "State the time and space complexity after describing an algorithm.",
    "When discussing alternatives, explain the trade-off as well as the benefit.",
    "Try checking edge cases, like duplicates or an empty input."
  ],
  topics: ["Big O notation", "Hash set operations", "Two-pointer technique"]
};

const setupScreen = document.querySelector("#setup-screen");
const interviewScreen = document.querySelector("#interview-screen");
const reportScreen = document.querySelector("#report-screen");
const setupForm = document.querySelector("#setup-form");
const topicInput = document.querySelector("#topic");
const topicCount = document.querySelector("#topic-count");
const answerForm = document.querySelector("#answer-form");
const answerInput = document.querySelector("#answer");
const sendButton = document.querySelector("#send-answer");
const leaveSessionButton = document.querySelector("#leave-session");
const chatHistory = document.querySelector("#chat-history");
const finishedPanel = document.querySelector("#finished-panel");
const errorBanner = document.querySelector("#error-banner");
const errorMessage = document.querySelector("#error-message");

let topic = "";
let difficulty = "Medium";
let questionIndex = 0;
let waitingForReply = false;

function showError(message) {
  errorMessage.textContent = message;
  errorBanner.hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function clearError() {
  errorMessage.textContent = "";
  errorBanner.hidden = true;
}

function showScreen(screen) {
  setupScreen.hidden = screen !== setupScreen;
  interviewScreen.hidden = screen !== interviewScreen;
  reportScreen.hidden = screen !== reportScreen;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function updateTopicCount() {
  topicCount.textContent = `${topicInput.value.length} / 80`;
}

function updateDifficultySelection() {
  for (const option of document.querySelectorAll(".difficulty-option")) {
    const radio = option.querySelector('input[type="radio"]');
    option.classList.toggle("is-selected", radio.checked);
  }
}

function appendMessage(role, text) {
  const message = document.createElement("div");
  message.className = `chat-message ${role}-message`;

  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "C";
    message.append(avatar);
  }

  const content = document.createElement("div");
  content.className = "message-content";

  const author = document.createElement("span");
  author.className = "message-author";
  author.textContent = role === "assistant" ? "CASEY" : "YOU";

  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  bubble.textContent = text;

  content.append(author, bubble);
  message.append(content);

  if (role === "user") {
    const avatar = document.createElement("div");
    avatar.className = "user-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "Y";
    message.append(avatar);
  }

  chatHistory.append(message);
  chatHistory.scrollTop = chatHistory.scrollHeight;
  return message;
}

function appendFeedback(text) {
  const note = document.createElement("p");
  note.className = "feedback-note";

  const sparkle = document.createElement("span");
  sparkle.setAttribute("aria-hidden", "true");
  sparkle.textContent = "✦";

  note.append(sparkle, document.createTextNode(` ${text}`));
  chatHistory.append(note);
  chatHistory.scrollTop = chatHistory.scrollHeight;
}

function updateQuestionProgress() {
  const segments = document.querySelectorAll("#question-progress .progress-segment");
  for (const [index, segment] of segments.entries()) {
    segment.classList.toggle("is-complete", index < questionIndex);
    segment.classList.toggle("is-current", index === questionIndex && questionIndex < MOCK_QUESTIONS.length);
  }

  if (questionIndex < MOCK_QUESTIONS.length) {
    const number = String(questionIndex + 1).padStart(2, "0");
    document.querySelector("#question-status").textContent = `QUESTION ${number} / 03`;
    document.querySelector("#question-progress").setAttribute("aria-label", `Question ${questionIndex + 1} of 3`);
  } else {
    document.querySelector("#question-status").textContent = "INTERVIEW COMPLETE";
    document.querySelector("#question-progress").setAttribute("aria-label", "Interview complete");
  }
}

function updateSendButton() {
  sendButton.disabled = waitingForReply || answerInput.value.trim().length === 0;
  leaveSessionButton.disabled = waitingForReply;
}

function mockReply(answeredQuestion) {
  if (!USE_MOCK) {
    throw new Error("Live interview service is not configured.");
  }

  return new Promise((resolve) => {
    window.setTimeout(() => {
      resolve({
        feedback: MOCK_QUESTIONS[answeredQuestion].feedback,
        nextQuestion: MOCK_QUESTIONS[answeredQuestion + 1]?.question ?? null
      });
    }, 500);
  });
}

function setReportList(selector, items) {
  const list = document.querySelector(selector);
  const elements = items.map((item) => {
    const listItem = document.createElement("li");
    listItem.textContent = item;
    return listItem;
  });
  list.replaceChildren(...elements);
}

function renderReport() {
  document.querySelector("#report-score").textContent = String(MOCK_REPORT.score);
  document.querySelector("#report-summary").textContent = MOCK_REPORT.summary;
  document.querySelector("#report-description").textContent = MOCK_REPORT.description;
  document.querySelector("#report-verdict").textContent = MOCK_REPORT.verdict;
  document.querySelector("#report-topic").textContent = topic;
  document.querySelector("#report-difficulty").textContent = difficulty;
  setReportList("#report-strengths", MOCK_REPORT.strengths);
  setReportList("#report-improvements", MOCK_REPORT.improvements);
  setReportList("#report-topics", MOCK_REPORT.topics);
}

function startInterview(event) {
  event.preventDefault();
  clearError();

  const enteredTopic = topicInput.value.trim();
  const selectedDifficulty = setupForm.querySelector('input[name="difficulty"]:checked');

  if (enteredTopic.length < 1 || enteredTopic.length > 80) {
    showError("Enter a topic between 1 and 80 characters to get started.");
    return;
  }

  if (!selectedDifficulty) {
    showError("Choose an interview difficulty to get started.");
    return;
  }

  topic = enteredTopic;
  difficulty = selectedDifficulty.value;
  questionIndex = 0;
  waitingForReply = false;
  chatHistory.replaceChildren();
  finishedPanel.hidden = true;
  answerForm.hidden = false;
  document.querySelector("#session-indicator").textContent = "SESSION IN PROGRESS";
  document.querySelector("#interview-topic").textContent = topic;
  document.querySelector("#interview-difficulty").textContent = difficulty;
  updateQuestionProgress();
  updateSendButton();
  showScreen(interviewScreen);

  appendMessage("assistant", "Hi! I’m Casey. We’ll take this one question at a time. There’s no rush—talk through your thinking whenever you’re ready.");
  appendMessage("assistant", MOCK_QUESTIONS[questionIndex].question);
}

async function sendAnswer(event) {
  event.preventDefault();
  clearError();

  const answer = answerInput.value.trim();
  if (!answer || waitingForReply || questionIndex >= MOCK_QUESTIONS.length) {
    return;
  }

  const answeredQuestion = questionIndex;
  const submittedMessage = appendMessage("user", answer);
  answerInput.value = "";
  waitingForReply = true;
  updateSendButton();

  try {
    const reply = await mockReply(answeredQuestion);
    appendFeedback(reply.feedback);
    questionIndex += 1;
    updateQuestionProgress();

    if (reply.nextQuestion) {
      appendMessage("assistant", reply.nextQuestion);
    } else {
      document.querySelector("#session-indicator").textContent = "SESSION COMPLETE";
      answerForm.hidden = true;
      finishedPanel.hidden = false;
    }
  } catch {
    submittedMessage.remove();
    showError("We couldn’t get a reply just now. Please try sending your answer again.");
    answerInput.value = answer;
  } finally {
    waitingForReply = false;
    updateSendButton();
    if (!finishedPanel.hidden) {
      document.querySelector("#show-report").focus();
    }
  }
}

function returnToSetup() {
  clearError();
  showScreen(setupScreen);
}

function openReport() {
  clearError();
  renderReport();
  showScreen(reportScreen);
}

topicInput.addEventListener("input", updateTopicCount);
for (const radio of setupForm.querySelectorAll('input[name="difficulty"]')) {
  radio.addEventListener("change", updateDifficultySelection);
}

setupForm.addEventListener("submit", startInterview);
answerForm.addEventListener("submit", sendAnswer);
answerInput.addEventListener("input", updateSendButton);

document.querySelector("#dismiss-error").addEventListener("click", clearError);
document.querySelector("#leave-session").addEventListener("click", returnToSetup);
document.querySelector("#show-report").addEventListener("click", openReport);
document.querySelector("#practice-again").addEventListener("click", returnToSetup);

updateTopicCount();
updateDifficultySelection();
