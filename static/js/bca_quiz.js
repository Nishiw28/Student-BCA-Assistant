// BCA Career Interest Quiz

const quizData = [
    {
        question: "Which activity do you enjoy most?",
        options: ["Writing code and solving logic puzzles", "Creating graphics and visual designs", "Managing projects and working with teams", "Analyzing data and finding patterns", "Building websites and apps"],
        weights: { developer: [5,0,1,2,3], designer: [0,5,1,1,3], manager: [1,1,5,2,2], analyst: [2,1,2,5,2], webdev: [3,3,2,1,5] }
    },
    {
        question: "What kind of work environment do you prefer?",
        options: ["Solving complex technical problems independently", "Collaborating with creative teams", "Leading and organizing people", "Working with data and reports", "Building products users will love"],
        weights: { developer: [5,1,1,2,2], designer: [1,5,1,1,3], manager: [1,2,5,1,2], analyst: [2,1,1,5,2], webdev: [2,3,1,1,5] }
    },
    {
        question: "Which subject interests you most?",
        options: ["Data Structures & Algorithms", "UI/UX Design", "Business Management", "Statistics & Analytics", "Web Development"],
        weights: { developer: [5,0,1,3,3], designer: [0,5,1,0,3], manager: [1,1,5,1,1], analyst: [3,0,2,5,2], webdev: [3,3,1,2,5] }
    },
    {
        question: "What is your career goal?",
        options: ["Software Engineer at a top tech company", "Creative Designer or UX Researcher", "Project Manager or Business Analyst", "Data Scientist or AI Engineer", "Full-Stack Developer or Startup Founder"],
        weights: { developer: [5,0,2,3,3], designer: [0,5,1,0,2], manager: [2,1,5,2,2], analyst: [3,0,2,5,2], webdev: [3,2,1,1,5] }
    },
    {
        question: "Which skill are you most excited to develop in BCA?",
        options: ["Programming in Java/C++/Python", "Design tools like Figma/Photoshop", "Leadership and communication", "Machine Learning & AI", "React, Node.js, or Django"],
        weights: { developer: [5,0,1,3,2], designer: [0,5,1,0,2], manager: [1,1,5,1,1], analyst: [3,0,1,5,2], webdev: [2,2,1,1,5] }
    }
];

const careers = {
    developer: { title: "Software Developer / Engineer", emoji: "💻", desc: "You have a strong aptitude for programming and problem-solving. BCA will give you an excellent foundation in computer science to become a skilled developer.", skills: ["Java, Python, C++", "Data Structures", "OOP Concepts", "System Design"] },
    designer: { title: "UI/UX Designer / Web Designer", emoji: "🎨", desc: "You have a creative mindset with interest in user interfaces and visual design. BCA combined with design skills will open great opportunities.", skills: ["HTML/CSS", "Figma", "User Research", "Visual Design"] },
    manager: { title: "Project Manager / Business Analyst", emoji: "📊", desc: "You have strong leadership and organizational skills. After BCA, consider MBA in IT or project management certifications.", skills: ["Project Management", "Agile/Scrum", "Business Analysis", "Communication"] },
    analyst: { title: "Data Analyst / Data Scientist", emoji: "📈", desc: "You are drawn to data, analytics, and AI. BCA gives you programming fundamentals; specialize in Python, ML, and data science.", skills: ["Python", "SQL", "Machine Learning", "Statistics"] },
    webdev: { title: "Full-Stack Web Developer", emoji: "🌐", desc: "You love building web applications and products. BCA is perfect for learning the full web development stack.", skills: ["HTML/CSS/JS", "React or Vue", "Node.js or Django", "Databases"] }
};

let currentQuestion = 0;
let scores = { developer: 0, designer: 0, manager: 0, analyst: 0, webdev: 0 };
let selectedAnswers = [];

function initQuiz() {
    const container = document.getElementById('quizContainer');
    if (!container) return;
    renderQuestion();
}

function renderQuestion() {
    const container = document.getElementById('quizContainer');
    if (!container) return;
    
    if (currentQuestion >= quizData.length) {
        showResult();
        return;
    }
    
    const q = quizData[currentQuestion];
    const progress = ((currentQuestion) / quizData.length) * 100;
    
    container.innerHTML = `
        <div class="quiz-progress mb-4">
            <div class="d-flex justify-content-between mb-2">
                <span class="text-muted small">Question ${currentQuestion + 1} of ${quizData.length}</span>
                <span class="text-muted small">${Math.round(progress)}%</span>
            </div>
            <div class="progress" style="height:6px;border-radius:3px;">
                <div class="progress-bar bg-primary" style="width:${progress}%"></div>
            </div>
        </div>
        <div class="quiz-question">${q.question}</div>
        <div class="quiz-options">
            ${q.options.map((opt, i) => `
                <label class="quiz-option" onclick="selectOption(${i})">
                    <input type="radio" name="quizOpt" value="${i}">
                    <span>${opt}</span>
                </label>
            `).join('')}
        </div>
        <div class="mt-4 d-flex justify-content-between">
            ${currentQuestion > 0 ? `<button class="btn btn-outline-primary" onclick="prevQuestion()"><i class="fas fa-arrow-left me-2"></i>Previous</button>` : '<div></div>'}
            <button class="btn btn-primary" onclick="nextQuestion()" id="nextBtn" disabled>
                ${currentQuestion === quizData.length - 1 ? 'See Result <i class="fas fa-star ms-2"></i>' : 'Next <i class="fas fa-arrow-right ms-2"></i>'}
            </button>
        </div>
    `;
}

function selectOption(index) {
    document.getElementById('nextBtn').disabled = false;
    document.querySelectorAll('.quiz-option').forEach((opt, i) => {
        opt.classList.toggle('selected', i === index);
    });
    selectedAnswers[currentQuestion] = index;
}

function nextQuestion() {
    const selected = selectedAnswers[currentQuestion];
    if (selected === undefined) return;
    
    // Add score
    const q = quizData[currentQuestion];
    Object.keys(q.weights).forEach(career => {
        scores[career] += q.weights[career][selected];
    });
    
    currentQuestion++;
    renderQuestion();
}

function prevQuestion() {
    // Reverse score for current question
    if (selectedAnswers[currentQuestion] !== undefined) {
        const q = quizData[currentQuestion];
        Object.keys(q.weights).forEach(career => {
            scores[career] -= q.weights[career][selectedAnswers[currentQuestion]];
        });
    }
    currentQuestion--;
    renderQuestion();
}

function showResult() {
    const topCareer = Object.entries(scores).sort((a,b) => b[1]-a[1])[0][0];
    const result = careers[topCareer];
    
    const container = document.getElementById('quizContainer');
    container.innerHTML = `
        <div class="text-center mb-4">
            <div style="font-size:4rem">${result.emoji}</div>
            <h3 class="text-primary mt-3">${result.title}</h3>
            <p class="text-muted">${result.desc}</p>
        </div>
        <div class="row g-3 mb-4">
            <div class="col-12">
                <h6 class="text-primary mb-3">Key Skills to Focus On:</h6>
                <div class="d-flex flex-wrap gap-2">
                    ${result.skills.map(s => `<span class="badge bg-primary fs-6 fw-normal px-3 py-2">${s}</span>`).join('')}
                </div>
            </div>
        </div>
        <div class="text-center">
            <a href="/bca" class="btn btn-outline-primary me-2"><i class="fas fa-redo me-2"></i>Retake Quiz</a>
            <a href="/ai" class="btn btn-primary"><i class="fas fa-robot me-2"></i>Ask AI About This Career</a>
        </div>
    `;
    
    // Reset quiz state
    currentQuestion = 0;
    scores = { developer: 0, designer: 0, manager: 0, analyst: 0, webdev: 0 };
    selectedAnswers = [];
}

document.addEventListener('DOMContentLoaded', initQuiz);
