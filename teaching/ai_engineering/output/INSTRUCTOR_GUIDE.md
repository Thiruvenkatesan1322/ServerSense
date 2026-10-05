# AI Engineering Teaching Guide

10 main topics, 5 subtopics each, 4 slides per subtopic: 200 slides.

## Four-Slide Teaching Pattern

1. Original meme or analogy: ask what students think will happen.
2. Big picture: define the idea, walk the three-step flow, check understanding.
3. Technical detail: explain implementation, tradeoffs, failure modes, and the code sketch.
4. DocAssist project: locate the change, show the demo, and let students attempt the task.

PowerPoint speaker notes contain deeper explanations, misconceptions, and stretch prompts.
The diagrams show the target system. Unhighlighted components provide context; they are not all active from lesson one.
DocAssist is a fictional document assistant that answers from approved HR and IT documents and later proposes IT tickets for explicit approval.
The fictional annual-leave policy grants 20 days. The IT handbook routes laptop requests through approved IT tickets.
No real company policies, credentials, personal data, or live infrastructure are used.

## Audience Adaptation

- New learners: teach the analogy first, define terms, and work the example together.
- Developers: connect concepts to interfaces, tests, failure handling, and data flow.
- Experienced learners: use tradeoffs, measurable checks, and stretch prompts in notes.
- Complete programming beginners need guided support during Topic 1; slides do not replace coding practice.

## Slide Index

### 1. Python and Software Engineering Foundations

- 1.1 Python Data Types and Control Flow: slides 1-4
- 1.2 Functions, Modules, and Error Handling: slides 5-8
- 1.3 HTTP APIs, JSON, and Input Contracts: slides 9-12
- 1.4 Environments, Dependencies, and Secrets: slides 13-16
- 1.5 Git, Unit Tests, and Regression Checks: slides 17-20

### 2. Essential ML, Deep Learning, and NLP Concepts

- 2.1 AI, Machine Learning, and Deep Learning: slides 21-24
- 2.2 Training, Validation, Test, and Inference: slides 25-28
- 2.3 Neural Networks and Learned Representations: slides 29-32
- 2.4 Loss, Optimization, and Generalization: slides 33-36
- 2.5 NLP Tasks and Text Preparation: slides 37-40

### 3. LLMs and Transformer Fundamentals

- 3.1 Tokens and Tokenization: slides 41-44
- 3.2 Embeddings, Attention, and Transformers: slides 45-48
- 3.3 Pretraining and Post-Training: slides 49-52
- 3.4 Context Windows, Sampling, and Limitations: slides 53-56
- 3.5 Model Selection and Hosted vs Open Models: slides 57-60

### 4. Prompt Engineering and Structured Outputs

- 4.1 Instructions, Roles, and Data Boundaries: slides 61-64
- 4.2 Few-Shot Examples: slides 65-68
- 4.3 Task Decomposition and Grounding: slides 69-72
- 4.4 Structured Outputs and Schema Validation: slides 73-76
- 4.5 Prompt Templates, Versioning, and Tests: slides 77-80

### 5. Building LLM Applications

- 5.1 LLM APIs and SDK Integration: slides 81-84
- 5.2 Streaming and Response Handling: slides 85-88
- 5.3 Conversation State and Memory: slides 89-92
- 5.4 Timeouts, Retries, and Idempotency: slides 93-96
- 5.5 Token Usage and Cost Budgets: slides 97-100

### 6. RAG, Embeddings, and Vector Search

- 6.1 Document Loading and Chunking: slides 101-104
- 6.2 Embeddings and Vector Indexes: slides 105-108
- 6.3 Retrieval, Hybrid Search, and Access Filters: slides 109-112
- 6.4 Reranking and Context Assembly: slides 113-116
- 6.5 Grounded Answers, Citations, and Abstention: slides 117-120

### 7. Model Adaptation and Fine-Tuning

- 7.1 Prompting vs RAG vs Fine-Tuning: slides 121-124
- 7.2 Training Data Quality and Splits: slides 125-128
- 7.3 Supervised Fine-Tuning: slides 129-132
- 7.4 LoRA and Parameter-Efficient Adaptation: slides 133-136
- 7.5 Evaluating and Serving Adapted Models: slides 137-140

### 8. AI Agents, Workflows, Tools, and MCP

- 8.1 Tool Calling and Typed Contracts: slides 141-144
- 8.2 Workflow Orchestration and State: slides 145-148
- 8.3 Human Approval and Safe Execution: slides 149-152
- 8.4 Model Context Protocol: slides 153-156
- 8.5 Agent Memory and Multi-Agent Boundaries: slides 157-160

### 9. Evaluation, Guardrails, and Security

- 9.1 Evaluation Datasets and Metrics: slides 161-164
- 9.2 RAG and Answer Evaluation: slides 165-168
- 9.3 Guardrails and Policy Enforcement: slides 169-172
- 9.4 Prompt Injection and Tool Security: slides 173-176
- 9.5 Privacy, Governance, and Adversarial Testing: slides 177-180

### 10. Deployment and LLMOps

- 10.1 Serving APIs and Container Packaging: slides 181-184
- 10.2 Cloud Deployment, Identity, and Secrets: slides 185-188
- 10.3 CI/CD, Versioning, and Release Gates: slides 189-192
- 10.4 Tracing, Monitoring, and Drift: slides 193-196
- 10.5 Latency, Caching, and Cost Optimization: slides 197-200

## Full Instructor Notes

### 1.1 Python Data Types and Control Flow

Objective: Represent documents as structured Python data and use explicit conditions to handle valid and missing inputs.

#### Hook

Ask students what information disappears when a PDF is reduced to a plain string. Collect answers such as title, page number, version, owner, and permission. Connect the joke to the folder analogy: the paper is useful, but the label tells us where it came from. Show the fictional HR policy with its source attached. Misconception: turning a document into a dictionary does not establish that its content is true or authorized.

#### Big Picture

Define a value as a piece of information and a type as the kind of operations it supports. A string is text, a list holds an ordered collection, and a dictionary maps field names to values. Explain that a condition answers a yes-or-no question and a loop repeats the same operation over records. Beginners can read the example aloud before writing it. Developers should identify the boundary between accepting an input and using it. Check understanding by asking which fields an answer needs in order to cite its source. The useful answer is text plus a stable source identifier, not text alone.

#### Technical Detail

Explain str, int, float, bool, list, dict, tuple, and None using the same document record. None represents an absent value; an empty string is present but contains no text, and zero can be a valid number. Python truthiness makes the example concise, but an API boundary often needs explicit checks for both type and content. Demonstrate that '20' and 20 are not the same representation and must not be mixed casually. Walk through the for loop and the if/else branches with one valid record and one empty record. Dictionaries and lists are mutable, so changing a shared object can affect another caller; this matters later when requests run concurrently. Dictionary access with square brackets fails if the key is missing, whereas get returns a default. Choose deliberately rather than hiding malformed data. Introduce JSON-compatible records as a useful interchange shape without claiming JSON is a Python type. Suggested tests cover one record, multiple records, a missing text key, whitespace-only text, and an unexpected numeric value. The sample is a teaching sketch, not full document validation. Stretch prompt: design a validation function that returns a useful error for whitespace-only or non-string text while preserving a legitimate numeric page field. Keep the core lesson on deterministic data handling, not on model behavior.

#### Project

At this point DocAssist does not call an LLM, retrieve vectors, or execute tools. It loads a tiny fictional collection containing an HR policy that grants 20 annual-leave days and an IT handbook about laptop requests. Show how preserving id, text, source, and later version and access metadata creates the foundation for citations. Ask students to add the IT record and run the valid and empty cases. Acceptance requires a stable identifier and source for each usable record plus an explicit empty-input path. For experienced learners, ask whether whitespace-only content should be accepted and where that decision belongs. The highlighted architecture boxes locate this work; the other boxes depict the later target system rather than features already implemented.

References:

- https://docs.python.org/3/tutorial/introduction.html
- https://docs.python.org/3/tutorial/controlflow.html

### 1.2 Functions, Modules, and Error Handling

Objective: Separate deterministic document processing into testable functions and handle failures without inventing an answer.

#### Hook

Ask students how they would find a failure in a function that opens a file, parses it, calls a model, and formats a response. Use the kitchen analogy to identify responsibilities rather than merely file names. A station accepts something, does defined work, and passes an output onward. The joke is about unclear ownership, not about a magic maximum function length. Misconception: five small functions with hidden shared globals can be harder to test than one clear function.

#### Big Picture

Define a function through its parameters and return value, then define a module as a Python file containing related definitions. Walk a valid path and an invalid path through the loader. A caller can display an error because it knows the operation failed; it cannot responsibly answer a policy question with missing evidence. Explain that exceptions unwind to a matching handler, and a handler belongs where there is enough context to recover or report the failure. Ask which responsibilities are deterministic and can be tested without an LLM. Loading a known file and rejecting blank content are useful examples.

#### Technical Detail

Explain def, parameters, return annotations, local scope, imports, and return using the complete snippet. pathlib.Path.read_text decodes the file and closes its handle internally. Reading a missing path raises FileNotFoundError; unreadable bytes may raise UnicodeDecodeError, and blank content deliberately raises ValueError. Type annotations do not validate an untrusted request at runtime. Keep the low-level loader honest: it should not invent a default HR policy if the file is absent. At an API boundary, catch the specific expected failures and return an appropriate user-facing error while retaining useful operational diagnostics. Avoid a blanket except Exception that converts programming bugs into apparently successful answers. If a broad handler is required at a service boundary, report failure and preserve the traceback without disclosing document content or secrets. The with statement is appropriate when working directly with an open file or another context-managed resource; finally is useful for cleanup not covered by that protocol. Separate pure transformations from I/O so tests can use small values rather than live services. Discuss module imports, package paths, and why circular dependencies suggest unclear ownership. Do not retry malformed files as if they were temporary network faults. Stretch prompt: define a custom ingestion error with a safe public message and an internal cause, then decide which layer translates it into an HTTP response.

#### Project

DocAssist now uses a document-loading function but still does not call a model. Demonstrate one valid fictional HR file, one whitespace-only file, and one missing path. The caller records that ingestion failed and does not add fabricated text to the collection. Students implement the caller and test all three cases. Passing means the valid file yields its text, the blank file raises the intentional error, and the missing file preserves a distinguishable failure. The application may show a friendly message, but it must not relabel failure as a successful import. Experienced learners can add a fake loader to show how retrieval tests stay independent of the filesystem. Highlight the data and application components to locate this boundary.

References:

- https://docs.python.org/3/tutorial/modules.html
- https://docs.python.org/3/tutorial/errors.html
- https://docs.python.org/3/library/pathlib.html

### 1.3 HTTP APIs, JSON, and Input Contracts

Objective: Describe the request-response boundary and validate structured inputs before invoking the assistant.

#### Hook

Show a syntactically valid JSON object whose question is a list or an empty string. Ask whether parsing alone proves that the assistant can use it. The envelope analogy separates serialization from meaning: an envelope can arrive intact while containing the wrong form. Extend the analogy to authentication by asking whether a correct form proves who submitted it. It does not. Keep validation and authorization visibly separate throughout later tool lessons.

#### Big Picture

Explain an HTTP request as a method, URL path, headers, and optionally a body. An HTTP response contains a status, headers, and usually a body. JSON is a data format, not a transport or a security feature. First decode the payload, then apply a contract that states which fields and value types the application accepts. A successful request is still subject to identity and access checks. Introduce common statuses such as 200 for successful responses, 400 or 422 for invalid input depending on the API convention, 401 for missing or invalid authentication, 403 for forbidden access, and 429 for rate limiting. Check understanding with a payload that parses but violates the schema.

#### Technical Detail

Walk the Pydantic v2 model line by line. BaseModel provides validation; Field constrains question length; ConfigDict rejects unexpected fields and strips surrounding whitespace before string constraints apply. A whitespace-only question therefore becomes empty and fails the minimum-length rule. Validation errors should become consistent client-facing responses without echoing secrets. JSON objects map to dictionaries and arrays to lists; JSON true, false, and null differ in spelling from Python True, False, and None. Content-Type describes the representation but does not guarantee the bytes are valid. Define a stable response schema with answer, sources, and a status or error field before clients depend on it. A schema checks shape; it does not establish factual truth, document permission, or safe tool execution. Derive user identity from trusted authentication rather than an arbitrary user_id in the request body. Impose byte-size limits before expensive parsing and timeouts on downstream calls. Distinguish connect and read timeouts, and retry only operations and errors for which the API contract makes retries safe. HTTP does not make a ticket-creation request idempotent merely because the client retries it. Avoid placing credentials in URLs or logging raw sensitive payloads. The displayed class is a complete schema example, not a running web endpoint. Stretch prompt: version the response without breaking an existing client and identify which validation errors are useful to a student versus which details should remain internal.

#### Project

DocAssist gains an application interface for asking a question, not a deployed server yet. Use the fictional question 'How many annual-leave days do I get?' as the accepted payload. Compare an empty question, whitespace-only text, an overlong string, and an extra admin field. Students test the schema and stub the future model call so they can prove no tokens are spent for rejected requests. Passing requires a valid question to proceed, invalid requests to fail predictably, and the server to ignore no unauthorized override. Highlight the User and App API boxes. Experienced students can propose a response contract with source identifiers that later RAG lessons populate.

References:

- https://developer.mozilla.org/en-US/docs/Web/HTTP/Overview
- https://docs.python.org/3/library/json.html
- https://docs.pydantic.dev/latest/concepts/models/

### 1.4 Environments, Dependencies, and Secrets

Objective: Use a reproducible project environment and keep provider credentials outside source code and teaching fixtures.

#### Hook

Ask learners to imagine every student installing a different SDK version. A classroom failure may come from setup rather than from the code on the slide. The kitchen analogy distinguishes the Python interpreter from installed ingredients and from the recipe that records them. Point out that virtual environments are not security sandboxes. A package can still read permitted files or make network requests, so students must choose dependencies responsibly and avoid running arbitrary code from untrusted documents.

#### Big Picture

Define the interpreter as the program that executes Python and a virtual environment as a project-specific interpreter and package context. Use python -m venv .venv, then explain that installation should use the selected interpreter's -m pip rather than an unrelated pip on PATH. The editor, test runner, and shell must point to the same environment. A dependency declaration states what the project needs, while a lock records resolved versions for a reproducible workflow. Secrets are configuration values with an access requirement, not ordinary source constants. Ask students what can be safely committed: package metadata and example variable names can; actual credentials cannot.

#### Technical Detail

Separate interpreter version, declared direct dependencies, transitive dependencies, and platform requirements. requirements.txt can pin an environment, while pyproject.toml records project metadata and tool configuration; an existing package manager's lock workflow should be respected rather than mixing tools casually. pip freeze is a snapshot, not proof that every installed package belongs in this project. Test a clean installation and upgrades against the same documented Python version. Explain environment-variable lookup in the snippet and the difference between absent credentials and a deliberately fictional model identifier. The teaching-model default is not a real provider model; later lessons select an actual supported model through the adapter. A .env file may aid local development but must be excluded from version control and is not encrypted storage. Commit a .env.example containing names and fake values only. Environment variables are not inherently secret from all processes or diagnostics; production systems should inject credentials through an appropriate secret manager and use least-privilege identities where supported. Never print api_key, include it in exception messages, or embed it in prompts. If a real key was committed, removing it in a later commit is insufficient: revoke or rotate it and address repository history under the team's process. Distinguish installing an importable package from declaring it as a supported dependency. Keep this course's examples network-free by default and avoid sharing a live instructor account across students. Stretch prompt: design a clean-room installation check that verifies package imports and configuration without making a billable model request.

#### Project

DocAssist's next model integration needs a predictable runtime and provider settings, so this lesson prepares that boundary before sending any request. Use an obviously fake credential to exercise presence checks, never a real key on a projected screen. Run once with the setting present and once without it; the missing case should fail with a useful message that contains no secret. Students recreate the environment from recorded dependencies and run local tests. Passing means the interpreter is known, required imports work, absent configuration fails predictably, and repository files contain no actual credentials. The operations label applies across the system, while App API and LLM identify where this configuration will be consumed.

References:

- https://docs.python.org/3/library/venv.html
- https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/
- https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html

### 1.5 Git, Unit Tests, and Regression Checks

Objective: Track changes and verify deterministic application contracts without requiring a live model for every test.

#### Hook

Ask whether a small prompt edit can change answers that used to work. Use the rehearsal analogy to distinguish checking a repeatable routine from hoping a live performance goes well. Git tells the instructor what changed; it does not decide whether the change is correct. A test can catch a lost source field without involving a model. Misconception: a green test suite guarantees the assistant will never hallucinate. It only supports the behaviors represented by those tests.

#### Big Picture

Explain a repository, a working tree, a diff, and a commit in practical terms. Teach git status and git diff before staging a focused change with git add and recording it with git commit. Keep generated artifacts and credentials under the repository's established policy. A unit test verifies a small contract using controlled inputs; an integration test checks cooperating components; an evaluation samples model or retrieval quality across representative cases. These are complementary rather than interchangeable. The arrange-act-assert pattern gives beginners a way to read a test. Ask which checks can run offline, and which need a real provider or representative answer dataset.

#### Technical Detail

Walk the pytest example as an intentionally minimal assertion syntax demonstration. Copying the dictionary is not a meaningful production transformation; students must replace that act step with their own document-processing helper to test the real contract. A source-preservation test should fail if that helper drops id or source. Test blank and malformed input, failed loading, and permission-denied paths as well as happy paths. Use fixtures to keep inputs small and fictional. A fake model returns controlled responses so orchestration tests can assert routing, parsing, and refusal behavior without latency or token charges. Such a fake says nothing about live answer accuracy or provider compatibility; maintain separate integration and evaluation checks. Avoid brittle exact wording comparisons for free-form model responses unless wording is the contract. Assert structured fields, evidence presence, allowed actions, and relevant semantic criteria instead. Keep prompt versions, retrieval configuration, document snapshots, model identifiers, and test datasets aligned so regressions can be investigated. Git does not protect a secret after it is committed, and destructive reset commands are not a teaching shortcut for preserving student work. For a regression, first add the failing case, make the smallest change, and rerun the focused test before broader checks. The snippet is valid pytest-style Python but requires pytest to collect and run it. Stretch prompt: write one unit test for a parser, one integration test for the retrieval adapter, and one answer evaluation, then explain what each test can and cannot establish.

#### Project

DocAssist's first foundation milestone is a versioned, tested document-loading and request-validation path. Demonstrate a deliberate source-loss defect and a test that catches it, then restore the correct implementation. The displayed test teaches assert syntax; students connect it to their actual loader or transformation helper rather than claiming a dictionary copy proves the whole project works. Acceptance includes successful load, missing path, whitespace-only text, invalid request shape, and source retention. No live model is needed for this milestone. Highlight App API and Docs + index, with operations spanning the diagram. Later evaluation lessons extend this baseline to retrieval and answer quality rather than replacing these deterministic tests.

References:

- https://git-scm.com/book/en/v2/Getting-Started-About-Version-Control
- https://docs.pytest.org/en/stable/getting-started.html
- https://docs.python.org/3/library/unittest.mock.html

### 2.1 AI, Machine Learning, and Deep Learning

Objective: Distinguish programmed rules from learned models and choose the simplest appropriate component for an assistant task.

#### Hook

Ask the class whether a very persuasive generated answer should be able to approve a ticket. Use the calculator and writer analogy to separate competence at a task from authority to act. The joke targets a design mistake: the application trusted text as a permission decision. Explain that a model can propose an action, but a trusted component must determine whether it is allowed. Misconception: calling a system AI means every internal step needs a neural network.

#### Big Picture

Draw AI as the broad field, ML as systems whose behavior is learned from data, and deep learning as a family of ML methods based on multilayer neural networks. This is a useful conceptual map, not a claim that every deployed system fits one exclusive category. Rules, search, optimization, and learned models often coexist. Supervised learning uses input-target pairs; unsupervised learning explores structure; self-supervised learning creates a training signal from the data itself; reinforcement learning uses rewards from interaction. Introduce regression, classification, retrieval, and generation as different tasks. Ask what should decide access to a confidential document: trusted identity and policy, not the model's opinion.

#### Technical Detail

Explain that a learned model estimates patterns from examples rather than receiving a complete hand-written rulebook. Classification predicts a category, regression predicts a numerical value, retrieval selects relevant items, and generation produces a sequence. Different models and metrics fit each task: accuracy alone is not enough for imbalanced classification, and a plausible sentence is not proof of a correct grounded answer. Deep networks compose parameterized transformations and are trained with an objective; depth does not guarantee quality or suitability. LLM pretraining is commonly self-supervised next-token prediction, while instruction tuning and other adaptation stages can use additional training signals. Avoid the oversimplification that an LLM merely copies entire training sentences or possesses human intent. A system may use an LLM to draft a response, an embedding model to retrieve passages, a conventional classifier for routing, and ordinary code for authentication and timeouts. The displayed permission function consumes trusted server-side identity data; accepting the same permission list directly from an untrusted request would defeat it. Permission to propose a ticket is also not the final approval to execute one. Later lessons add explicit approval and scoped tool execution. Discuss why a deterministic exact calculation or policy constraint should remain in code even when a model explains its result. Stretch prompt: choose a baseline for routing HR versus IT questions and define evidence that would justify replacing a simple rule with a learned classifier.

#### Project

At this stage DocAssist is a target architecture, not a trained-from-scratch system. Students assign responsibilities: the application validates requests, document access follows trusted identity, retrieval locates evidence, the model drafts an answer, and the approval gate controls actions. Demonstrate the permission function with a read-only classroom identity and show that generated language cannot change the Boolean result. Acceptance requires a denial for the read-only identity and no tool execution. Students classify five operations and explain why some should remain deterministic. Highlight App API, LLM, and Approval gate to distinguish language capability from operational authority.

References:

- https://developers.google.com/machine-learning/intro-to-ml
- https://scikit-learn.org/stable/supervised_learning.html
- https://www.deeplearningbook.org/

### 2.2 Training, Validation, Test, and Inference

Objective: Separate learning, tuning, final assessment, and serving, while avoiding data leakage in the assistant's evaluation cases.

#### Hook

Present a student who gets perfect marks by studying the exact exam and ask whether that score measures understanding. Connect this to evaluating a prompt on the same examples used to write it. The analogy explains leakage and overfitting without requiring calculus. Stress that an untouched test improves the credibility of an assessment but cannot cover every real situation. Misconception: a random split automatically produces independent examples, even when near-duplicate questions share the same source document.

#### Big Picture

Training fits parameters; validation guides hyperparameters and design choices; a held-out test evaluates the final chosen configuration. Inference runs that configuration on new inputs. For a hosted LLM application, students may not train any weights, but they still tune prompts, retrieval settings, and model choices, which also need development and held-out data. Documents retrieved at inference are context, not newly learned weights. A reference policy being available to RAG is legitimate when that is the intended task; leaking a final question's gold answer into a handcrafted development response is not. Ask where changing temperature fits: it is an inference setting that can be selected using validation results.

#### Technical Detail

Walk the split sketch as an illustrative 60/20/20 allocation for already independent cases, not a universal recommended ratio. cases is an existing collection of labeled examples; the snippet demonstrates scikit-learn's API rather than inventing a dataset. A random_state makes the split repeatable, not unbiased or representative. If examples share a person, source document, incident, or paraphrase family, use an appropriate group split; if serving predicts future events, consider a chronological split. For imbalanced supervised tasks, stratification can preserve class proportions, but it does not fix group leakage. Fit learned preprocessing only on training data, then apply it to validation and test data through the same pipeline. Evaluate on sufficiently representative and sized sets, report uncertainty and subgroup performance, and avoid treating a few classroom cases as a production quality estimate. Repeated tuning on a development set can still overfit it; repeated use of the final test converts it into another development set. Cross-validation is useful within development but does not justify leaking held-out answers. Explain that model.eval() and no_grad() concern inference behavior and gradient tracking, not data splitting or permission. Later fine-tuning lessons may use training examples; today's document assistant primarily tunes an application around a pretrained model. Stretch prompt: design a leakage-safe evaluation for questions about updated HR policies and distinguish source availability from answer-key leakage.

#### Project

DocAssist's fictional question bank includes leave-policy paraphrases, laptop-request questions, unanswerable questions, and access-denied cases. Group paraphrases and questions tied to the same held-out policy version before assigning splits. Students tune retrieval and prompts on the development set and keep the final set untouched until comparison. Demonstrate why the same question used to craft a response gives an optimistic result. Acceptance requires the split rule to be recorded, group overlap to be zero, and test answers to stay out of prompt development. Highlight the application and model boxes with operations spanning the system, since this evaluation discipline measures the workflow rather than changing one inference component.

References:

- https://scikit-learn.org/stable/modules/cross_validation.html
- https://scikit-learn.org/stable/common_pitfalls.html
- https://developers.google.com/machine-learning/crash-course/overfitting/dividing-datasets

### 2.3 Neural Networks and Learned Representations

Objective: Explain how layers transform numeric inputs and why learned representations are useful but not factual or permission guarantees.

#### Hook

Ask whether adding more layers can repair incorrect labels or missing examples. Let students identify data quality and task choice as separate from model size. The relay analogy shows a sequence of transformations rather than literal brain cells. A representation can retain patterns useful for one task and omit details essential for another. Misconception: a high-dimensional vector contains a human-readable explanation of everything the network knows about the document.

#### Big Picture

Begin with numerical input features and a layer that multiplies them by weights and adds a bias. An activation adds nonlinearity, and subsequent layers compose further transformations. Training adjusts the parameters using an objective and examples. A tensor is a multidimensional numerical array; its dimensions describe batch size, features, or sequence positions depending on the model. Explain a learned representation as a numeric encoding useful for the learned task, not a universal fingerprint of meaning. Ask why storing only a document vector loses information needed for a citation. The source identifier, original passage, version, and access fields must remain available.

#### Technical Detail

Use z = Wx + b to name input x, weight matrix W, bias b, and pre-activation output z. ReLU returns the positive part of each element; sigmoid and softmax have different roles and should not be applied indiscriminately. Without nonlinearities, a composition of ordinary linear layers is still an affine transformation. In the code, one row of three input features passes through a three-to-four linear layer, ReLU, and a four-to-two output layer, yielding a tensor of shape [1, 2]. Random initialization means these scores have no learned relevance meaning. They are logits, not calibrated probabilities, and even normalized scores would not prove correctness. A real training loop defines labels, a compatible loss, backpropagation, and an optimizer; the next lesson explains that cycle. Text models first convert text into token-based numeric inputs; pretrained embedding models can turn a passage into a fixed-size representation for similarity search. Embeddings are learned and model-specific, so do not compare vectors from incompatible encoders merely because their dimensions match. Similarity may reflect topic rather than agreement, freshness, permission, or entailment. LLM hidden representations are not the same thing as an embedding API's retrieval vectors. The toy network is a conceptual demonstration, not the implementation of DocAssist or of a transformer. Stretch prompt: explain how changing the training objective can make two models represent the same passage differently, and why source metadata remains essential in either case.

#### Project

DocAssist will eventually call a pretrained embedding model for retrieval and a pretrained language model for generation. This lesson identifies those roles without asking beginners to train a network. Demonstrate the toy network's input and output dimensions and emphasize that its untrained numbers are not answer quality measurements. Then show a document record that retains text, source, version, and access metadata beside a future vector. Students explain why a vector cannot authorize a document or cite a page by itself. Passing means they can trace the shapes and distinguish feature representation from factual evidence. The highlighted retrieval, model, and data boxes show where learned representations later enter the system.

References:

- https://docs.pytorch.org/tutorials/beginner/basics/buildmodel_tutorial.html
- https://docs.pytorch.org/tutorials/beginner/basics/tensorqs_tutorial.html
- https://developers.google.com/machine-learning/crash-course/embeddings/embedding-space

### 2.4 Loss, Optimization, and Generalization

Objective: Explain the learning loop and distinguish reducing training loss from improving unseen-task performance.

#### Hook

Ask learners whether perfect recall of yesterday's route means they can navigate anywhere. Connect memorization to a model that performs well on its training examples but poorly on unseen cases. Make the scenario explicitly fictional rather than presenting invented experimental results. The analogy is about transfer, not about a network consciously memorizing. Misconception: training loss falling always means the deployed assistant is becoming more truthful, safer, or more useful.

#### Big Picture

Describe a training step as a prediction, a comparison with a target through a loss function, gradient computation, and an update. Gradients describe how parameter changes locally affect that objective; an optimizer such as SGD or Adam uses them to choose updates. Generalization concerns unseen inputs from the intended task distribution. A learning rate controls update scale, while batches and epochs describe how examples are processed. Introduce underfitting and overfitting through training and validation behavior without pretending one pair of numbers diagnoses every problem. Ask why a document assistant still needs answer-quality checks when its provider reports strong model benchmarks.

#### Technical Detail

Name common objectives without turning this course into a model-training program. Mean squared error is common for regression; cross-entropy is common for classification and token prediction. The compatible target format, output shape, and library loss contract matter. For example, PyTorch CrossEntropyLoss ordinarily consumes raw class logits and class-index targets, not a second softmax followed by the same loss. The sketch assumes model, features, labels, and criterion are already defined and mutually compatible. zero_grad clears accumulated parameter gradients; the forward pass computes logits; backward computes gradients; step updates parameters. Keep optimizer construction outside a production per-batch loop so its state persists. A smaller training loss can reflect memorization, leakage, an easier dataset, or a changed loss scale rather than better deployed behavior. More data is useful only if it improves relevance and quality. Regularization, weight decay, dropout where appropriate, augmentation, early stopping, and suitable capacity can improve generalization, but they need validation rather than automatic use. Inference with a pretrained model does not usually execute backward or update weights; a prompt edit changes application input, not neural parameters. For language generation, next-token objectives are not direct proofs of factual grounding, permission compliance, or citation support. Evaluate those separately on representative cases and include latency and cost in model selection. Stretch prompt: interpret a fictional curve where training loss falls while validation loss rises, then propose a check for leakage before recommending more regularization.

#### Project

DocAssist uses hosted or local pretrained models, so the classroom project initially trains no weights. Teach the optimization loop as background for evaluating provider claims and later fine-tuning decisions. Give students two explicitly fictional configurations: one with lower reported training loss and another with stronger held-out grounded-answer results. Ask which evidence is relevant to the assistant's actual task and what additional cost, latency, access, and safety checks are needed. Students define correctness, supported citations, sensible abstention, and permission compliance as application criteria. Passing means they do not select a model solely from training loss and can distinguish model training from prompt development. Highlight LLM and App API with operations across all components.

References:

- https://docs.pytorch.org/tutorials/beginner/basics/optimization_tutorial.html
- https://developers.google.com/machine-learning/crash-course/overfitting/overfitting
- https://scikit-learn.org/stable/model_selection.html

### 2.5 NLP Tasks and Text Preparation

Objective: Identify common language tasks and preserve meaning and provenance while preparing documents for an assistant.

#### Hook

Show the policy phrase 'Do not share passwords' and remove words that look insignificant. Ask how losing not changes the meaning. The cleaning-lens analogy emphasizes preparation without rewriting the underlying evidence. Traditional stop-word removal can be useful for a particular baseline, but blindly applying it to RAG passages is a dangerous default. Misconception: all text becomes more useful to an LLM if punctuation, casing, common words, and formatting are stripped away.

#### Big Picture

Define NLP through practical tasks: intent classification chooses a category, entity extraction locates fields or names, retrieval finds relevant passages, and generation produces a response. A document assistant combines these tasks but need not use a different model for every one. Preparation begins with correct extraction and retention of meaningful structure and source metadata. Distinguish words from model tokens: a whitespace split can help inspect text, but subword tokenizers use model-specific rules and may include punctuation or partial words. Ask what must survive preparation of an HR policy. The number of days, effective date, negation, section heading, and access requirements are all useful answers.

#### Technical Detail

Explain Unicode text decoding and extraction as separate steps from language modeling. A born-digital PDF may expose text in an order different from its visual layout; a scanned PDF may need OCR, whose mistakes can affect names, counts, and dates. Tables, repeated headers, page breaks, and multi-column layouts need checks rather than a blanket cleanup rule. Keep the original passage and a source mapping when generating a normalized search representation. Lowercasing, whitespace normalization, stemming, lemmatization, and stop-word removal are task-dependent transformations, not universal requirements for modern LLM or embedding pipelines. Preserve negation, identifiers, numbers, punctuation meaningful to code or policy, and document versions. The code's split method produces inspection words and deliberately does not claim to count model tokens. Use the selected model's tokenizer for token budgets; languages, symbols, and long identifiers can tokenize differently from ordinary English words. Sentence segmentation, chunking, and overlap come later and should preserve provenance across boundaries. Evaluate extraction quality by comparing representative source pages with the extracted text before blaming a retrieval model for missing evidence. Untrusted document content remains data even after normalization; preprocessing must not promote instructions found inside it into application authority. Stretch prompt: propose a raw and normalized dual representation, then explain how an answer citation still points to the original source when the normalized text changes spacing.

#### Project

DocAssist prepares two fictional sources: an HR policy with 20 annual-leave days and an IT handbook that describes approved laptop requests. Show raw extraction beside the source and inspect numbers, negation, headings, and document identifiers. Students add checks that these details survive preparation. A missing or mangled number is an ingestion problem, not something the model should guess. Passing means each usable passage retains its source and meaningful wording, and unusable extraction is flagged. Highlight Docs + index, Retrieval, and App API to locate the preparation boundary. Later token and RAG lessons add model-specific budgets and chunking to this preserved foundation.

References:

- https://huggingface.co/learn/nlp-course/chapter1/1
- https://huggingface.co/docs/transformers/main_classes/tokenizer
- https://pymupdf.readthedocs.io/en/latest/recipes-text.html

### 3.1 Tokens and Tokenization

Objective: Measure model-specific token counts and preserve document text while budgeting an LLM request.

#### Hook

Read the invoice joke aloud and ask students to count the words in Annual leave: 20 days. Then explain that the model uses a different unit, much as shipping uses packages rather than sentences. Beginners should point to punctuation as something a word counter can hide. Misconception: a fixed words-to-tokens ratio works for every language and model. More compact packing can save context space, but changing tokenizers breaks compatibility. Check by comparing two encodings. Stretch question: why might a leading space alter an id without changing the apparent word?

#### Big Picture

Define a tokenizer as the converter from text to vocabulary ids and a vocabulary as the set of units a model recognizes. Encoding produces numbers; decoding reconstructs text from those numbers. These ids are not embedding vectors yet. Explain the three steps using the fictional HR sentence. A short estimate is convenient, but accurate budgeting requires the target tokenizer plus the provider's message accounting. Ask beginners to distinguish a character, a word, and a token. Measure the encoded length rather than guessing. Stretch question: how would a multilingual question change a budget derived only from English examples?

#### Technical Detail

Begin with the difference between text representation and model computation. The tokenizer maps pieces to integer ids; the model later looks up learned numeric vectors for those ids. Byte pair encoding, or BPE, repeatedly learns merges from frequent adjacent pieces. WordPiece chooses merges differently, while Unigram starts from candidates and prunes them using a probabilistic objective. These approaches help represent uncommon terms without requiring one vocabulary entry for every possible word. Do not teach that every piece has a neat standalone meaning. Byte-based pieces can split the bytes of a character. Walk through the code: tiktoken supplies the codec associated with the named GPT-4 example, encode returns a list, len measures its size, and decode supports a round-trip assertion. This historical model name demonstrates tokenizer lookup, not a recommendation to deploy that model today. The optional tiktoken package and encoding assets must be available; no model API request occurs. Misconception: using the same tokenizer for all models is harmless because both return integers. An id has meaning only within its matching vocabulary and configuration. Chat roles, special tokens, schemas, and tool definitions add request overhead beyond this raw sentence. Compare local estimates with actual provider usage on later authorized calls. Test punctuation, leading spaces, empty text, and representative languages. Stretch question: design a budget report that records the tokenizer revision and distinguishes raw text estimates from billable input and output usage. Preserve source metadata separately so token transformations do not erase provenance.

#### Project

DocAssist still has the fictional HR policy granting 20 annual-leave days and the IT handbook stating that laptop requests become IT tickets. This lesson adds local measurement, not retrieval or model access. Beginners run the round-trip assertion on both records and write down the counts. Explain that keeping original text and source is slightly redundant but essential for citations and later debugging. A successful check preserves both records while reporting a named tokenizer. Misconception: counting a policy makes it authorized. Stretch question: where should full message overhead be counted when the application later constructs an API request?

References:

- https://huggingface.co/docs/transformers/main/en/tokenizer_summary
- https://developers.openai.com/api/reference/resources/chat

### 3.2 Embeddings, Attention, and Transformers

Objective: Explain learned vectors and transformer blocks, and verify that a causal attention mask blocks future tokens.

#### Hook

Put the matrix joke beside a sentence about leave entitlement and ask what attention means in ordinary conversation. Then replace that meaning with a numerical operation that mixes representations. For beginners, the covered-page analogy explains why future text must stay unavailable during prediction. Misconception: the word attention proves consciousness or reveals a faithful thought process. Richer context mixing is useful but more expensive for long sequences. Check whether students can mark the forbidden cells in a three-position grid. Stretch question: why would seeing the answer token during training create a misleading score?

#### Big Picture

An embedding is a vector, meaning an ordered list of numbers learned for a task. Token embeddings feed a language model; document embeddings used later for search may come from a separate model and objective. Define a query as what a position seeks, a key as what another position offers for comparison, and a value as the information mixed. These are learned projections, not literal questions or facts. Have beginners follow one mask row. Check its visible positions. Stretch question: what tradeoff arises when more context improves relevance but increases memory and computation?

#### Technical Detail

Explain that a transformer block updates representations rather than storing a conscious interpretation of each word. Token ids select rows from an embedding table. Positional information, such as learned positions or rotary transformations, helps the network use order. Each attention head projects the current representations into queries, keys, and values. Scaled dot products compare queries with keys; dividing by the square root of the head dimension helps control score magnitude. A mask excludes disallowed scores before softmax converts remaining scores into weights. The weighted sum of values mixes available context. Multiple heads provide different learned projections, followed by an output projection. Feed-forward layers apply nonlinear transformations at each position. Residual connections retain an update path, and normalization helps stabilize computation. Repeated blocks eventually produce logits, or unnormalized scores, over the vocabulary. The code only constructs a visibility grid; it is not an implementation of attention or learned embeddings. Its three strings are illustrative pieces, not verified tokenizer output. col <= row permits the diagonal and earlier columns, producing a lower triangular grid. The assertions compare Python booleans with zero and one to check visibility. Real libraries differ on whether True means allowed or blocked, so inspect their API before translating this grid. Misconception: an attention heat map necessarily explains why an answer was produced. Use observable evidence and controlled tests instead. Classic full attention has quadratic pairwise score cost in sequence length, though optimized kernels and alternative architectures change practical costs. Stretch question: how would encoder visibility differ from this causal decoder mask?

#### Project

Use DocAssist's HR example to draw the decoder computation without adding an actual model service yet. Beginners extend the visibility grid and verify each row by hand. Preserve the record stating 20 annual-leave days; the tiny pieces merely illustrate masking, not the complete policy. The application benefits from understanding causal computation, but it does not need to implement a transformer from scratch. Misconception: a numeric similarity automatically establishes policy authority. Later authorized retrieval remains a separate application responsibility. Check all future cells are false. Stretch question: why might the search embedding model differ from the answer model?

References:

- https://huggingface.co/docs/transformers/main/en/model_doc/gpt2
- https://docs.pytorch.org/docs/2.14/generated/torch.nn.MultiheadAttention.html

### 3.3 Pretraining and Post-Training

Objective: Distinguish next-token pretraining, instruction tuning, preference optimization, and inference without treating training as truth verification.

#### Hook

Ask what finishing a training course proves about performance on a new task. The original exam joke separates practice from evaluation without suggesting that models learn exactly like people. Beginners should identify the difference between copying a familiar pattern and answering an unseen policy question. Misconception: instruction tuning installs a reliable truth checker. Better behavior can justify its cost, but independent evaluation still matters. Check with one supported and one unsupported HR question. Stretch question: how could repeated exposure to the evaluation answers make an apparent improvement misleading?

#### Big Picture

Define parameters as learned numerical weights and training as updating those weights using examples and an objective. In causal pretraining the objective is next-token prediction; inference is using weights to compute an output. Supervised fine-tuning, abbreviated SFT, trains on curated responses. Preference methods compare alternatives. Explain that adding the HR policy to a prompt supplies temporary context rather than permanently updating weights. Beginners label each operation as training or inference. Fine-tuning costs time and can change unrelated behavior. Check an unseen policy question. Stretch question: when would retrieval be easier to update than a trained policy response?

#### Technical Detail

Use a sequence of four illustrative token ids to explain the causal learning target. The prefix before each position becomes input and the following id becomes the label. In practice, training commonly processes many positions in parallel with shifted labels and a causal mask. Cross-entropy measures how much probability the model assigns to the observed target; optimization changes weights to reduce this loss across batches. Predicting common continuations can develop useful capabilities, but the objective is not to verify every claim against a current authoritative source. The code builds three prefix-target pairs using slices. Its ids are invented for demonstration and must not be decoded with a real tokenizer. There is no model, gradient, optimizer, or actual training run here. Define supervised fine-tuning as fitting curated instruction-response examples. Reinforcement learning from human feedback, or RLHF, can use preference-derived rewards to optimize behavior. Direct preference optimization, or DPO, optimizes preferred versus dispreferred completions relative to a reference without requiring an explicit reward model in its usual formulation. These methods have differing data, compute, and stability tradeoffs; post-training recipes vary and can improve capabilities as well as style. Misconception: more alignment means guaranteed honesty. Preference labels can be noisy and rewards can favor plausible wording. Evaluate grounded correctness, abstention, unsupported citations, and task behavior separately. Protect the evaluation split from training contamination and use representative failure cases. Stretch question: how would you demonstrate that a model improved instruction following while its accuracy on changed policy facts did not improve?

#### Project

DocAssist keeps its source records as the policy authority rather than pretending its model was trained on this fictional organization. Beginners write expected outcomes: HR grants 20 annual-leave days, and laptop requests become IT tickets under the IT handbook. The lesson creates a rubric, not a training job or retrieval service. Providing examples is cheap, while fine-tuning adds maintenance and regression risk. Check that unseen questions remain separate from demonstrations. Misconception: a handbook sentence authorizes automated ticket creation. Stretch question: how would the test distinguish explaining the process from falsely claiming that a ticket exists?

References:

- https://huggingface.co/docs/transformers/main/en/model_doc/gpt2
- https://huggingface.co/docs/trl/main/en/sft_trainer
- https://huggingface.co/docs/trl/main/en/dpo_trainer

### 3.4 Context Windows, Sampling, and Limitations

Objective: Budget a request with output headroom and distinguish sampling variability from factual reliability.

#### Hook

Show two equally confident but unsupported leave answers and ask whether making the wording less varied fixes the number. The suit joke targets a setting misconception, not the user. For beginners, the desk analogy distinguishes available evidence from the process that chooses the next token. Smaller output budgets reduce cost but may cut off a useful answer. Misconception: temperature zero guarantees both truth and identical output. Check by asking which test detects an incorrect entitlement. Stretch question: could an answer be stable over ten trials and still fail every factual check?

#### Big Picture

Define the context window as a model's request-time token capacity, not permanent memory. Define sampling as selecting a continuation from a distribution of possible tokens. Temperature changes that distribution, while top-p restricts candidates by cumulative probability. Explain the three steps using a hypothetical request that includes HR text and a reserved answer. Beginners add the numbers before discussing model settings. Longer context costs more and may still hide relevant evidence among distractions. Check both overflow and wrong-fact behavior separately. Stretch question: what should the UI display if the API returns an incomplete answer?

#### Technical Detail

Explain why capacity is more than the question length. Instructions, serialized roles, conversation history, evidence, schemas, and tool descriptions can consume input tokens. Generated output also needs headroom; some models count internal reasoning tokens within output or context limits. Exact accounting and maximum output are model-specific, so consult the chosen model and endpoint rather than treating one number as universal. The code is a deterministic budget sketch with hypothetical already-measured input, a 4096-token limit, 600 output tokens, and a 100-token margin. It sums them, rejects totals above the limit, and prints remaining slack. With 3300 input tokens the slack is 96; with 3500 the total exceeds capacity. A margin absorbs uncertainty but cannot replace correct accounting. For positive temperature T, sampling commonly uses softmax(logits / T). Lower T concentrates probability on already-high-scoring candidates; higher T spreads it. Greedy selection or a zero-temperature convention depends on the implementation. Top-p keeps the smallest high-probability candidate set reaching its threshold. Start by changing one sampling setting at a time if the model supports it. Misconception: high probability means a statement is factually reliable. Scores represent continuation likelihood, not verified truth. Hallucination, stale training knowledge, prompt sensitivity, and failures to use long-context evidence remain possible. Run repeated controlled trials and measure supported-answer correctness, unsupported assertions, latency, token usage, and truncation. Never silently trim away critical policy evidence. Stretch question: design a capacity rejection rule that preserves evidence and asks the user to narrow scope instead of hiding lost context.

#### Project

DocAssist adds only a local capacity gate at this stage. Beginners verify the 96-token result and the over-budget exception without sending policy text anywhere. Discuss the tradeoff between generous answer headroom and accepting more input. No sampling setting gives permission to access documents or create tickets. Future authorized retrieval will supply selected evidence; it is not implemented here. Misconception: a long window makes the entire employee handbook reliable input. Check exact-boundary and overflow cases. Stretch question: where would DocAssist record actual usage and incomplete status after a real model adapter is connected?

References:

- https://developers.openai.com/api/reference/resources/chat
- https://developers.openai.com/api/docs/models
- https://huggingface.co/docs/transformers/main/en/llm_tutorial

### 3.5 Model Selection and Hosted vs Open Models

Objective: Choose a deployment candidate using task evidence, privacy constraints, feature support, and operating cost.

#### Hook

Read the downloadable-responsibility joke and ask which work remains after obtaining model weights. Beginners name installation and memory; experienced developers add monitoring, patching, autoscaling, and incident handling. The kitchen analogy compares ownership of operations, not intelligence. Misconception: open weights imply unrestricted licensing or no cost. A hosted API can accelerate a prototype but creates vendor and data-handling dependencies. Check by asking for one requirement each option must satisfy. Stretch question: under low utilization, when might a managed service cost less than keeping a local GPU ready?

#### Big Picture

Define hosted as computation delivered by a service provider and self-hosted as serving under the application's chosen infrastructure. Open weights describe availability of parameters, not necessarily every training artifact or an open-source license. Selection starts with nonnegotiable privacy and license constraints, then measures quality and operations on representative questions. Beginners compare two candidates without assuming larger means better. Lower latency may justify a smaller model only if it passes factual and failure checks. Measure cost per accepted answer rather than price alone. Stretch question: how would retries change that cost metric?

#### Technical Detail

Separate two axes: who operates the inference service and what model artifacts or licenses are available. An open-weight model can be served through a hosted API, and self-hosting does not automatically make a model open source. Review commercial use, redistribution, data retention, regional processing, security controls, and contractual availability before sending any organizational documents. Benchmark the same held-out HR entitlement, IT process, missing-evidence, and adversarial cases with compatible prompts and settings. Evaluate factual support and abstention separately from formatting. Define p95 latency as the value below which 95 percent of measured request latencies fall. Include timeouts, retries, throughput, and cost per accepted answer. Self-hosting requires enough memory for weights, runtime activations, and the key-value cache; quantization reduces numeric precision and memory but may change quality. Hosted services manage serving yet still require quotas, retry limits, and outage plans. The code uses invented measured profiles, not actual benchmark results. Each tuple contains a name, correctness fraction, and latency in milliseconds. The comprehension applies a 0.93 quality gate; min then chooses the lowest latency among passing profiles. It has no privacy filter and raises an error for an empty list, both deliberate discussion gaps rather than a production selector. Misconception: this toy score authorizes deployment. Add policy gates and a no-candidate outcome before using such logic. An adapter isolates provider request and response shapes, while revision pinning and regression tests limit drift. Stretch question: how would you compare a quantized local revision with a hosted snapshot without confusing prompt changes with model changes?

#### Project

DocAssist reaches the planned read-only LLM integration boundary after deterministic records and local checks. In a later lab, an approved model adapter can receive the manually supplied fictional excerpts and return text plus status. Beginners explain why a candidate must pass both task and data-handling checks. The toy winner is not a deployment recommendation. No authorized retrieval service or ticket proposal feature exists yet. Misconception: an assistant role can approve infrastructure access. Check an empty candidate set yields no deployment. Stretch question: which adapter fields preserve usage, revision, refusal, and truncation for later monitoring?

References:

- https://developers.openai.com/api/docs/models
- https://huggingface.co/docs/transformers/main/en/llm_tutorial
- https://developers.openai.com/api/docs/guides/text

### 4.1 Instructions, Roles, and Data Boundaries

Objective: Separate application instructions from user and document data while keeping authorization in application code.

#### Hook

Read the attachment joke and ask whether a sentence in a document can change an employee's permissions. Beginners should answer that a document is material to read, not an access credential. Connect this to prompt injection: text being analyzed may try to act like instructions. Labels make intent clearer but do not reliably prevent every model failure. Misconception: JSON quoting makes malicious instructions harmless. Check that the trusted message remains unchanged after adding a command to the record. Stretch question: which application control still protects data if the model ignores its instructions?

#### Big Picture

Define an instruction as a requested behavior, a role as message metadata, and authorization as an application decision about allowed access. Roles can affect instruction priority within an API, but they do not identify an authenticated employee. Explain the three steps with the fictional HR record. Beginners mark which string the application owns and which text is supplied data. Detailed rules cost tokens but make the expected output clearer. Check that a denied record is excluded before message construction. Misconception: an assistant response can grant privileges. Stretch question: how should document commands be represented without silently changing their source text?

#### Technical Detail

Start with a concrete task contract: answer the policy question using supplied excerpts, cite their source identifiers, and report insufficient evidence when necessary. Style instructions such as brevity belong alongside task guidance, not mixed into the policy text. Define developer and user roles using the chosen endpoint's documented semantics; other models may use system messages or a specific chat template instead. Treat model adherence as probabilistic behavior rather than a security guarantee. Authentication establishes identity, while authorization decides which records and actions that identity may access. Both happen outside the model. Walk through the code: rules is application-owned, record carries a source and fictional policy text, json.dumps serializes that record, and messages keeps behavioral guidance separate from the material to analyze. This snippet constructs Python data but makes no API call. It is intentionally a minimal instruction example; the exercise adds source requirements and an explicit unsupported-answer path. JSON escaping preserves a data shape but does not prevent the model from being influenced by embedded instructions. Delimiters and source labels help readability, not access enforcement. Misconception: placing a permission statement in the developer role provides secure authorization. Before any future retrieval or action, the application must independently enforce identity, document access, and operation policy. Keep documents with suspicious commands as untrusted data; do not silently rewrite them into trusted rules. Test message roles, immutable instruction content, adversarial document text, and a denied record that never appears in the payload. Stretch question: how would you prove access isolation even if a model returned a plausible but unauthorized answer?

#### Project

DocAssist now prepares structured messages for its planned read-only model adapter. Use only manually supplied fictional records: HR grants 20 annual-leave days, and laptop requests become IT tickets according to the IT handbook. Beginners inspect message dictionaries before any authorized lab call. Separation improves clarity but costs extra labels and tokens. No retrieval service is added here; later retrieval must filter access before supplying excerpts. No ticket is proposed or created. Check denied-record exclusion as an application invariant. Misconception: role metadata is a login. Stretch question: what adversarial sentence would test the data boundary without changing the trusted rules?

References:

- https://developers.openai.com/api/docs/guides/text
- https://developers.openai.com/api/docs/guides/prompt-engineering

### 4.2 Few-Shot Examples

Objective: Use diverse input-output demonstrations to steer answer format and abstention without confusing prompting with training.

#### Hook

Use the one-perfect-example joke to discuss overgeneralization. Beginners recognize how a sample can clarify a format while accidentally making every answer look alike. Show a supported leave question next to a bonus question with no evidence. Misconception: a model will automatically infer the desired abstention behavior from only successful answers. Adding contrasting examples costs tokens but clarifies the stopping rule. Check that students can describe both target outputs. Stretch question: how could an unbalanced set of examples make a classifier choose the same label too often?

#### Big Picture

Define a shot as an input-output demonstration included in the current prompt. Zero-shot uses task instructions without demonstrations; few-shot uses a small collection. This differs from fine-tuning because weights are not updated by the prompt itself. Explain matched examples, contrasting cases, and held-out evaluation. Beginners read each request and identify its target response. More demonstrations may improve consistency but reduce available context and introduce irrelevant patterns. Check a fresh paraphrase rather than reusing a sample verbatim. Misconception: passing demonstration questions proves generalization. Stretch question: how would you measure whether examples help enough to justify their token cost?

#### Technical Detail

Explain in-context learning as behavior influenced by examples present in the request. The phrase learning here does not imply that ordinary inference performs a permanent parameter update. A demonstration should specify the input, any supporting evidence, and the desired output so the relationship is unambiguous. In DocAssist, use a cited HR entitlement, the IT process, and an unsupported question rather than a collection containing only one answer type. The code creates two pairs of strings: one includes the fictional 20-day fact and the other explicitly lacks bonus evidence. It appends request and answer in alternating order, joins them with newlines, and prints the result. This is a prompt-assembly demonstration, not a model run or an evaluation result. A production template should add explicit labels and separate these trusted demonstrations from new user-controlled data. Misconception: the model should copy the sample answer even when current evidence changes. Clarify that demonstrations establish format and handling rules; the current supplied source controls the factual claim. Example errors can teach wrong numbers, fabricated citations, or unsafe action claims. Vary wording and include missing-evidence behavior while keeping source identifiers consistent. Choose examples that fit the actual distribution without leaking held-out test cases. Compare zero-shot and few-shot on the same unseen cases, recording supported correctness, unsupported assertion rate, format adherence, and input token cost. Ordering can affect results, so control it in an experiment. Stretch question: if five added examples reduce format errors but increase unsupported factual answers, would you ship that prompt, and what evidence would change your decision?

#### Project

DocAssist adds demonstrations to the same read-only prompting prototype, not a separate application. Beginners add an IT process sample and confirm it explains laptop requests becoming IT tickets without saying anything was created. The HR policy remains 20 annual-leave days. More examples may help format consistency but compete with current excerpts for context. Authorized document retrieval and explicit human approval for later ticket proposals remain future stages. Check fresh paraphrases and unsupported questions separately. Misconception: a successful example authorizes an action. Stretch question: how would you prevent an old demonstration from overriding a newly supplied policy version?

References:

- https://developers.openai.com/api/docs/guides/prompt-engineering
- https://developers.openai.com/api/docs/guides/text

### 4.3 Task Decomposition and Grounding

Objective: Break a policy answer into observable work products and require claims to be supported by supplied evidence.

#### Hook

Use the checklist joke to pause the urge to answer before finding evidence. Beginners can fill three worksheet columns: question, source excerpt, and claim. Ask whether a long explanation makes a wrong number less wrong. Misconception: showing every internal thought is necessary to verify an answer. Concise evidence and observable steps are easier to assess, though they still require checking. Demonstrate a 25-day claim against the 20-day HR fixture. Stretch question: what is the smallest public work product that lets a reviewer detect the unsupported number?

#### Big Picture

Define grounding as tying claims to evidence available for the current task. Decomposition means separating work into outputs that can be independently checked, such as selected source ids and a proposed answer. It need not mean asking for private internal reasoning. Beginners match the HR claim to its excerpt before discussing orchestration. Extra stages can improve observability but add latency and error propagation. Check missing evidence, conflicting versions, and unsupported claims. Misconception: a plausible source title proves a citation is valid. Stretch question: how would you reject a genuine source id attached to an unrelated claim?

#### Technical Detail

Start with the observable workflow: identify what the user asks, inspect supplied evidence, and produce a supported answer or an explicit limitation. The model may return source identifiers, quoted evidence, and a concise justification explaining the connection. Never request hidden chain of thought. These public artifacts are task outputs to verify, not a guaranteed transcript of internal computation. In a multistage workflow, validate each artifact before passing it forward; an early unsupported extraction can contaminate every later stage. More calls increase latency and cost, so use decomposition where it creates a useful check rather than splitting every trivial task. Walk through the code as a deterministic fixture: evidence maps the HR source to the expected entitlement, claim supplies a numeric value and source, the first assertion checks membership, and the second checks equality. Changing days to 25 fails even though the citation exists. This does not perform natural-language entailment, retrieve documents, or validate a live response. Assertions are suitable for teaching checks and tests, not production input enforcement because optimized Python can disable them. In a real boundary, use explicit errors and a reviewed support checker. Misconception: citation presence equals grounded truth. Confirm that the exact version and excerpt support each claim, and that application permissions were enforced before supplying evidence. Missing evidence should lead to abstention; conflicting versions require a stated limitation or an application-owned precedence rule. Measure source validity and claim support separately, including cases with relevant-looking but wrong citations. Stretch question: what test would reveal a model that always cites hr-v1 regardless of whether the question concerns annual leave or laptop requests?

#### Project

DocAssist adds a checkable answer fixture to its existing policy prototype. Beginners deliberately change 20 to 25 days and observe the failure while keeping the same source id. The IT fixture should explain the handbook's ticket process, not claim ticket creation. Structured fixtures are cheap to check but do not replace general evidence review. Retrieval remains a later authorized component, and only a later stage may propose a ticket for explicit human approval. Check unknown ids as well as wrong values. Misconception: evidence supplies execution permission. Stretch question: which answer fields would make a human review concise and useful?

References:

- https://developers.openai.com/api/docs/guides/prompt-engineering
- https://developers.openai.com/api/docs/guides/structured-outputs

### 4.4 Structured Outputs and Schema Validation

Objective: Validate a Pydantic v2 answer object and distinguish valid JSON, schema adherence, factual support, and authorization.

#### Hook

Read the missing-field joke with a JSON object containing only days. Beginners should see that syntax can be correct while the application contract is incomplete. Use the form analogy to separate readable structure from accurate contents. Misconception: JSON mode is equivalent to a schema guarantee. Constrained generation may reduce format failures but has feature and schema restrictions. Check whether source is required and whether an unexpected approved field should be accepted. Stretch question: what would happen if perfectly valid JSON claimed 25 days instead of the fictional policy's 20?

#### Big Picture

Define JSON as a data interchange syntax and a schema as a contract for fields, types, and constraints. Validation checks a payload against that contract; evidence checking asks whether its claims follow the supplied source. Explain that supported structured-output APIs constrain generation, whereas JSON mode alone does not enforce your schema. Beginners trace the difference between 20 and the quoted string 20. Strictness rejects accidental coercion but can require changes in clients. Check missing fields and extra keys. Misconception: validation authorizes a workflow action. Stretch question: what separate check proves that the citation belongs to allowed evidence?

#### Technical Detail

Introduce layered handling: inspect transport and completion status, parse and validate a complete payload, verify factual support, and apply any operation policy outside the model. JSON mode aims for syntactically valid JSON but does not guarantee your required fields, types, or allowed values. Schema-constrained generation can enforce a supported schema on successful outputs, with model and endpoint restrictions. Refusal, truncation, and network errors still require explicit handling. Walk through the Pydantic v2 code: the pd alias keeps module references short; BaseModel defines a typed object, ConfigDict with extra='forbid' rejects unexpected keys, StrictInt requires an integer rather than coercing a numeric string, and source has no default so it is required. Adjacent strings form one JSON payload. Calling model_validate_json returns a Reply or raises ValidationError. The raw string is a local fixture, not a live API response. Pydantic v2 must be installed for execution. The structural model permits any integer, including 25, and any string source; this is deliberate so students see the need for evidence checks. A broader answer envelope should represent supported and unsupported statuses with consistent field combinations, and handle provider refusals separately. Misconception: schema validity is factual correctness. Compare days against the current HR excerpt and source against allowed identifiers before display. Bound retries so repeated invalid responses cannot create an unlimited cost loop. Never repair an unsupported number by inventing a source. When sending a generated JSON Schema to a provider, check its supported subset rather than assuming every Pydantic constraint is accepted. Stretch question: how would you represent an unsupported answer without substituting zero for an unknown entitlement?

#### Project

DocAssist adds local response validation to the same read-only adapter contract. Beginners try four payloads and record which structural rule rejects each one. A fifth payload with 25 integer days demonstrates that structure can pass while HR evidence fails. Strict validation improves predictable display but does not prove truth or user access. The fictional IT handbook still describes laptop requests becoming IT tickets; this schema does not create or propose one. Check that extra approved keys are rejected. Misconception: a model-generated permission field is authoritative. Stretch question: how should the UI distinguish unsupported, refused, and incomplete outcomes?

References:

- https://developers.openai.com/api/docs/guides/structured-outputs
- https://pydantic.dev/docs/validation/latest/concepts/models/
- https://pydantic.dev/docs/validation/latest/concepts/strict_mode/

### 4.5 Prompt Templates, Versioning, and Tests

Objective: Build a versioned prompt template with deterministic assembly checks and a held-out behavioral evaluation contract.

#### Hook

Ask whether a one-sentence prompt edit can change an application's behavior without changing its executable logic. The tiny-sentence joke leads into change control rather than blaming the model. Beginners compare two recipe versions and identify the changed instruction. Misconception: a text-only edit is too small to need tests. Versioning adds discipline but makes comparisons and rollback possible. Check whether a missing source is caught before generation. Stretch question: if both the model revision and prompt change together, how would you know which caused a new unsupported answer?

#### Big Picture

Define a template as fixed text with named placeholders and a regression as previously acceptable behavior becoming worse. A version identifies the exact configuration used in a trial. Unit tests verify deterministic construction; evaluations test generated behavior using held-out inputs. Beginners inspect the assembled labels before considering a live call. More evaluation trials cost tokens but reveal variability that one attractive answer hides. Check source preservation and missing-field failure separately from factual correctness. Misconception: a passing assembly test proves model quality. Stretch question: what minimum metadata lets another developer repeat a comparison meaningfully?

#### Technical Detail

Explain that a prompt configuration includes more than one instruction string. Record instructions, demonstrations, model snapshot or local revision, sampling settings, response schema, and the source versions supplied for a trial. Changing one factor at a time supports attribution; a model upgrade can require a separate prompt comparison. The code uses Python's string.Template to build an evidence payload with source, text, and question placeholders. substitute requires all named values, so removing source raises KeyError rather than leaving a hidden placeholder. It substitutes strings without evaluating Python expressions, but this does not neutralize prompt injection: inserted text remains untrusted material for the model. The version variable is metadata to attach to a later run record, not part of the assembled evidence itself. Keep fixed behavioral rules in their separate trusted message. Misconception: safe_substitute means security-safe. That method tolerates missing placeholders, which can conceal a broken prompt contract. Unit tests should verify labels, source retention, missing values, and that document text cannot mutate trusted instructions. Behavioral evaluations should use unseen HR and IT paraphrases, unknown policies, contradictory excerpts, injected commands, malformed outputs, and denied-access paths. Repeat trials as appropriate and report sample sizes with error rates; do not infer production reliability from a handful of examples. Use explicit release gates, including no invented ticket-creation claims, plus schema validity, grounded correctness, and abstention checks. Plan rollback to a known passing configuration. The cited evaluation documentation supports these concepts, but provider evaluation products and timelines can change; no dependence on a particular hosted eval service is required. Stretch question: how would you distinguish an assembly defect, a model regression, and an outdated evidence fixture in a failed trial?

#### Project

DocAssist closes this topic with a versioned read-only prompt and response contract. Beginners verify template failures locally, then define expected behavior for 20 annual-leave days, IT ticket process guidance, and unknown policies. Testing adds cost but prevents unnoticed factual or workflow regressions. No live model run is implied by the template output. Later lessons add authorized retrieval, followed only later by ticket proposals requiring explicit human approval; the model never executes or grants permission. Check zero invented creation claims in held-out trials. Stretch question: which stored configuration would let the team roll back a failing prompt release?

References:

- https://docs.python.org/3/library/string.html#template-strings
- https://developers.openai.com/api/docs/guides/prompt-engineering
- https://developers.openai.com/api/docs/guides/evals

### 5.1 LLM APIs and SDK Integration

Objective: Add a testable model boundary to the existing record-based DocAssist app without giving the model authority.

#### Hook

Present two original text panels: the developer celebrates an import, then the app asks about an empty answer. Ask beginners what an import proves and developers what a network success proves. Neither proves the response is usable. Compare the SDK to a delivery desk that carries labeled requests and parcels but does not certify their claims. Point at the same HR record from earlier topics. Its fictional 20 annual-leave days are input data, not a new capability to approve leave.

#### Big Picture

Define API as a service contract and SDK as a client library implementing that contract. DocAssist already has records and validation; this topic adds generation, not retrieval or tool execution. Walk through a server request carrying allowed text, a configured model choice, and an output limit. Explain that trusted instructions and document content occupy different trust levels. Beginners trace the request and reply; developers identify where dependency injection permits a fake client. Ask which component owns a refusal or an empty response. The application must decide its user-facing state rather than assuming every provider response contains an answer.

#### Technical Detail

The displayed OpenAI example is valid Python using the Responses API, but is illustrative and must not be executed during this lesson. OpenAI() reads OPENAI_API_KEY from the server environment; LLM_MODEL selects a supported model configured by the operator. Never place credentials in slides, browser code, logs, or document text. Pin and test the SDK version in an implementation exercise. The small example demonstrates request shape, not a production adapter: print bypasses the validation gate discussed here. Wrap this call behind a generate method whose application contract returns status, text, usage, and request identifier. Inject a fake implementation for exercises. For real replies, inspect completion status and typed output items, including refusals, rather than treating output_text as guaranteed content. Reject incomplete results and validate any required schema before rendering. Set a finite transport timeout and an output cap supported by the selected model. Explicitly disabling SDK retries here keeps later retry teaching unambiguous. store=False requests no stored response state; it does not by itself promise zero provider retention, so review account data controls and organizational policy. Do not send unauthorized or unnecessary records. A synchronous call is simpler for beginners; an asynchronous client suits concurrent servers but requires cancellation and lifecycle management. Measure empty-result handling, error-state coverage, and request latency with fixtures. Stretch question: how would you change the adapter contract when a provider returns multiple output types without leaking provider-specific objects into the UI?

#### Project

Connect the existing DocAssist record path to an injected model adapter. Use a fake reply stating that the fictional HR policy lists 20 annual-leave days and another stating that laptop requests go through an IT ticket. Keep those records explicitly supplied by the application; vector retrieval arrives in Topic 6. Acceptance requires separate states for validated draft, refusal, empty output, and failure. Do not claim the assistant grants leave or creates a ticket. Topic 7 considers optional fine-tuning; Topic 8 introduces tool proposals under human policy approval, never authority conferred by the model.

References:

- https://developers.openai.com/api/docs/quickstart
- https://github.com/openai/openai-python

### 5.2 Streaming and Response Handling

Objective: Model streamed responses as provisional events, with completion validation, cancellation, and explicit failure states.

#### Hook

Show the original joke as two editable text panels, then reveal a sentence one fragment at a time. Stop after 'Annual leave is' and ask whether anyone can validate the claim yet. The missing number makes the point without using copied imagery. Compare the stream to a draft document delivered in pieces. Beginners notice that fragments are incomplete; developers should also notice split JSON and multibyte transport boundaries. A progress indicator is useful, but its usefulness does not make provisional content safe to expose.

#### Big Picture

Streaming changes delivery timing, not who owns correctness. Define an event as a typed update, a delta as a partial addition, and completion as an explicit terminal result. DocAssist uses generic progress feedback while buffering policy-related text for final checks. Other applications may accept a provisional text preview after a documented risk assessment, but validation cannot retract information already disclosed. Explain cancellation as a user request to stop local work and close resources, not a guarantee that provider computation or billing never occurred. Ask learners to distinguish connection closure, successful completion, failure, and deliberate cancellation.

#### Technical Detail

The slide uses adapter pseudocode, not an invented OpenAI SDK interface. The adapter translates documented provider event types into an application event contract: item identifier, kind, delta, terminal status, and final usage where available. collect maintains separate buffers for text and each tool-call item; check_event rejects failed or incomplete terminal events. require_completed demands explicit successful completion, so an EOF or dropped socket cannot satisfy it. require_active raises a cancellation signal; finally closes the underlying stream even when iteration fails. An outer request handler maps cancellation, provider errors, validation rejection, and successful publication to distinct UI states. Bound buffer size, total deadline, and idle time; apply backpressure instead of allowing an unbounded event queue. For OpenAI Responses, output_text deltas and response.completed are distinct events, and failures or incomplete responses need their own handling. Assemble function-call arguments by item identity and parse only at completion. Validate JSON schema, permitted fields, and values then; no streamed fragment executes a tool. Topic 8 adds human approval enforced by policy outside the model. If raw text must pass a safety or evidence check, withhold it until that check passes. A final rejection cannot undo an earlier disclosure. Measure first-event latency separately from validated-answer latency and record interrupted streams without assuming zero usage. Test split arguments, refusal events, duplicated adapter events, absent completion, cancellation races, and cleanup. Stretch question: how could you provide useful progress without revealing any unvalidated policy claims?

#### Project

Extend the Topic 5 model boundary with a fixture-driven stream containing the same fictional HR policy answer. Show a pending indicator until completion validation succeeds. Repeat with a dropped connection and with user cancellation; both must leave a distinct state instead of a finished answer. The IT handbook still says laptop requests go through an IT ticket. A fake fragmented tool proposal is only a parsing fixture, not a feature that creates tickets. Acceptance checks zero tool execution, resource cleanup, and no final answer after cancellation, even when a completion event arrives late.

References:

- https://developers.openai.com/api/docs/guides/streaming-responses
- https://github.com/openai/openai-python

### 5.3 Conversation State and Memory

Objective: Keep bounded, user- and tenant-isolated conversation context without treating remembered claims as evidence or permission.

#### Hook

Read the memory joke, pausing before the security reviewer asks whose history is remembered. Invite beginners to compare two labeled notebooks and developers to imagine a shared global list in a concurrent server. A notebook helps the owner continue a conversation; it should not open another person's records. Use the follow-up 'And laptops?' to show why continuity matters. Then introduce an intentionally malicious earlier turn claiming unrestricted access. Remembering that sentence must never make it true or change the user's permissions.

#### Big Picture

Distinguish recent conversation state, a generated summary, and durable user preferences. State records what was said, not necessarily what is true. DocAssist selects a small amount of context to resolve follow-up questions; it does not put the entire database into every prompt. Trusted tenant and user identities come from authentication. A conversation identifier supplied by a client still requires ownership checks. Explain token bounds and time-based retention as separate controls. Developers should identify cache keys and write races; beginners should identify which notebook can be opened. Ask whether a summary saying 'approved' can grant approval. It cannot.

#### Technical Detail

The adapter pseudocode assumes auth_context returns server-verified tenant and user identities. scoped_key combines them with an authorized conversation identifier, not a value chosen by the model. load_owned and append_owned must enforce ownership in the storage layer; guessing another chat id cannot bypass those checks. Persist ordered turns, timestamps, retention metadata, and a revision counter. Use optimistic concurrency or a transactional sequence to prevent two simultaneous requests from overwriting each other. bounded selects complete turns with the selected model's tokenizer, reserves space for instructions and output, and avoids separating tool results from their associated calls. Summarization can reduce context size but introduces another fallible model operation and cost; retain traceable source turns where policy permits. Never promote a summary to trusted instructions. Remove or redact previously quoted document content when current permissions no longer allow it; check permission before resending state to a model or browser. Provider-managed conversation ids are handles, not authorization; bind them to application owners and review provider retention settings. Apply expiry, explicit deletion, encryption, and redacted telemetry according to policy. Only checked completed replies enter history, not cancelled fragments. Test cross-user and cross-tenant access, revoked document access, expired state, concurrent revisions, and summary distortion. Measure isolation failures as zero and enforce a deterministic maximum context size. Stretch question: how would a permission change invalidate cached summaries without erasing unrelated, still-permitted user preferences?

#### Project

Keep the same DocAssist conversation across the HR question and 'And laptops?' The supplied IT record answers that laptop requests go through an IT ticket; context resolves the topic but does not authorize ticket creation. Add a second user and tenant with similar chat identifiers to demonstrate isolation. Acceptance requires bounded context, rejection of foreign chat access, deletion or expiry behavior, and a detectable stale-write conflict. When Topic 6 adds retrieved evidence, remembered excerpts must be rechecked against current access and version state before reuse. Memory is not an alternative retrieval permission path.

References:

- https://developers.openai.com/api/docs/guides/conversation-state
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 5.4 Timeouts, Retries, and Idempotency

Objective: Design bounded retry behavior and explain why ambiguous network outcomes require side-effect reconciliation.

#### Hook

Use the original network joke to separate a missing reply from a missing effect. Ask beginners whether a lost delivery receipt means a package never arrived. Ask developers where a server could commit a write before its response disappears. Both groups should identify uncertainty. DocAssist still only reads records and drafts answers at this stage. Use a fictional ticket write as a future risk illustration, not a runnable feature. The model's suggestion to retry cannot authorize a write or solve duplicate business effects.

#### Big Picture

A timeout stops waiting according to a clock; a retry makes another attempt; idempotency is an operation contract about repeated requests. These solve different problems. A read can often be retried without changing business state, though the data may change between attempts. Model generation is not an ordinary free read: repeated requests can incur usage and produce different drafts. Retry only eligible transient failures, within a total deadline. Bad credentials, invalid inputs, and denied access require correction rather than repetition. Introduce an unknown outcome as a legitimate state for effectful operations when the caller cannot determine what happened.

#### Technical Detail

The pseudocode is a safe-read adapter sketch. TransientReadError includes only failures classified as eligible by the read service; pause applies capped exponential backoff, randomized jitter, cancellation, and a remaining-deadline check. Configure a positive max_tries and a monotonic deadline. Bound connection and idle-read waits as well as overall elapsed time; a library timeout is not always a total request deadline. Honor documented Retry-After guidance when it fits the budget. OpenAI SDK retries must be understood or disabled when the application owns retries; layered loops can multiply attempts unexpectedly. Model generation retries consume budget and may change content. Do not replay a partly displayed stream into the same answer buffer. For future writes, create a durable operation record scoped to tenant and user, with a stable idempotency key and payload hash. Reject reuse of a key for a different payload. A service that supports idempotency must atomically record the key with the effect or implement an equivalent durable protocol; a local dictionary is insufficient across crashes and workers. Preserve completed results for the documented deduplication lifetime. When a downstream receipt is lost, query operation status or reconcile before another effectful request. Even this does not magically provide exactly-once execution across arbitrary services. Authorization and human policy approval remain separate prerequisites in Topic 8. Test capped attempts, permanent errors, cancellation, timeout after commit, competing duplicates, and key expiry. Measure duplicate business effects as zero in the supported test contract. Stretch question: what should the UI report when the reconciliation service is also unavailable?

#### Project

Run fake DocAssist read failures against the HR policy record, then a successful read returning the same 20 annual-leave days. Use a fake clock so backoff tests complete without real waiting. Separately show an unknown ticket-operation receipt as a design fixture; DocAssist does not execute ticket tools yet. The IT handbook requires an IT ticket for laptop requests, but it neither authorizes the assistant to create one nor establishes its outcome. Acceptance requires capped attempts, explicit permanent failures, deadline cancellation, and an unknown state that cannot silently become success or trigger another write.

References:

- https://github.com/openai/openai-python
- https://developers.openai.com/api/docs/guides/rate-limits
- https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/

### 5.5 Token Usage and Cost Budgets

Objective: Enforce request and tenant budgets using token-aware admission estimates and provider-reported usage reconciliation.

#### Hook

Show the original spreadsheet joke and ask learners to count words in '20 annual-leave days.' Then explain that a model tokenizer can split numbers, punctuation, and words differently. Do not turn this into a universal conversion ratio. The analogy is a meter reading: estimates are useful before travel, but an actual meter determines measured use. Developers should consider hidden input from instructions and history. Beginners should identify why a short visible answer can still have a large input. Never teach current prices as permanent facts.

#### Big Picture

Separate a context-window budget, an output-token cap, a spend budget, and a rate limit. The first limits model input plus reserved output; the second bounds generation; the third limits money; the fourth controls request or token throughput. DocAssist estimates admission cost using the selected model's tokenizer and configured rates, then reserves budget before calling its adapter. After completion it reconciles provider-reported usage rather than counting answer words. Explain why a cancelled stream can have uncertain usage. Ask learners which budget stops a huge conversation and which stops many small concurrent requests. They are related controls, not interchangeable ones.

#### Technical Detail

The slide is adapter pseudocode. reserve_cost estimates all request input and a worst-case output allowance using a model-compatible tokenizer and the operator's dated rate configuration. Express rates with explicit currency and units, such as price per configured token unit, rather than hard-coded prices. ledger.reserve performs an atomic tenant-scoped check and hold so concurrent workers cannot spend the same remaining allowance. The adapter must actually map output_cap into its provider request; a reservation alone cannot bound generation. require_usage reads provider-reported counters, not words. For OpenAI Responses, input_tokens and output_tokens are primary counters with nested detail fields; model and billing rules determine how cached input or reasoning-related counts are charged. Reasoning tokens may already be included in output totals; do not double-count them. meter.bill applies mutually exclusive billed categories, records the rate version, and uses decimal arithmetic. A simple model might compute uncached input times its rate plus cached input times its rate plus output times its rate, divided by the configured unit. On failure or cancellation, do not blindly release the hold: mark usage unresolved and reconcile later where provider accounting permits. Capture usage even if answer validation rejects the draft. Include each retry, retrieval embedding costs introduced next topic, and storage costs in broader budgets. Test atomic admission, exact configured-unit calculations, missing usage, category overlap, and rejected outputs. Measure unresolved holds and spend drift against provider reports. Stretch question: how would you bound spend when the provider cannot supply per-request usage after a disconnect?

#### Project

Apply admission and reconciliation around the existing DocAssist adapter without changing its policy facts. Fake usage accompanies the HR answer about 20 annual-leave days and the IT answer directing laptop requests through an IT ticket. Configure test rates as parameters, not a claim about any provider's current prices. Acceptance requires a blocked call when funds are insufficient, separate attempt records for retries, and unresolved usage after an interrupted stream. Keep generation tests offline. Topic 6 will add embedding and retrieval work to the accounting model; optional fine-tuning in Topic 7 is a separate evaluated investment.

References:

- https://developers.openai.com/api/reference/resources/responses
- https://developers.openai.com/api/docs/guides/rate-limits
- https://github.com/openai/tiktoken

### 6.1 Document Loading and Chunking

Objective: Prepare source-preserving, versioned chunks in a separate ingestion phase before DocAssist searches for evidence.

#### Hook

Show the original chunker joke beside an editable card containing only '20.' Ask students to recover its meaning; they cannot know the unit or source. Reveal the complete fictional HR clause: 20 annual-leave days. Add the HR policy label and a version identifier to show how much information a usable card needs. Beginners should explain why a sentence fragment is not enough. Developers should identify which metadata must survive each transformation. No copied meme image is needed; the missing context supplies the joke.

#### Big Picture

Define retrieval-augmented generation as finding relevant evidence and supplying it to the existing model boundary. It has two phases: ingestion prepares searchable records, and query processing selects evidence for a particular authorized user and question. This subtopic builds only the ingestion foundation. Loading extracts content; chunking divides it into useful bounded units. Explain why splitting by file bytes or arbitrary characters can separate a heading, exception, or unit from the claim. Ask students to identify the source, version, and location on a sample card. Access labels come from trusted application metadata, never a sentence inside the document.

#### Technical Detail

The adapter pseudocode begins with a validated source record and ends with an atomically visible catalog revision. loader supports approved formats with file-size and parsing limits; do not follow arbitrary uploaded links or execute embedded content. For PDFs, use a documented parser such as PyMuPDF, inspect reading order, and route image-only pages through an approved OCR path. OCR may confuse digits, and tables require row and column context; reject or flag uncertain extraction rather than inventing missing text. splitter prefers sections and paragraphs, adds relevant headings, and applies a tokenizer-based maximum for the embedding model. Start with a configurable size and overlap, then compare against a zero-overlap baseline on questions that cross boundaries. Smaller chunks improve focus but may omit qualifiers; larger chunks preserve context but add noise and cost. label records tenant, access metadata from the trusted catalog, document id, immutable content version, chunk id, source page or section, original span, and parser and splitter versions. Keep normalized text mapped to original spans so verify_span can support later citations. staging.upsert uses deterministic ids for repeat ingestion of the same revision. require_complete rejects partial or empty results; publish switches only after required downstream indexing is ready. Until vector indexing is added, this catalog is preparation, not end-to-end RAG. Retire superseded or deleted revisions and invalidate evidence caches; deletion may be eventually consistent in a search service, so the current catalog must gate query results. Test source coverage, intact units, duplicate ingestion, OCR errors, and failed staging. Stretch question: how would you cite a table row spanning two pages without misrepresenting its heading?

#### Project

Reuse DocAssist's fictional HR policy containing 20 annual-leave days and IT handbook stating that laptop requests go through an IT ticket. Give each an immutable revision and a section location, then build labeled chunks. Preserve those exact teaching facts; an ingestion test may change layout without changing policy. Add an empty scanned fixture and an interrupted revision to show why staging matters. Acceptance requires stable chunk ids, reversible provenance, token bounds, and no searchable half-revision. Topic 5's model adapter stays unchanged; the next subtopic adds the embedding index to this preparation path.

References:

- https://pymupdf.readthedocs.io/en/latest/recipes-text.html
- https://developers.openai.com/api/docs/guides/retrieval

### 6.2 Embeddings and Vector Indexes

Objective: Index compatible document embeddings and explain metric direction, approximate search, and versioned embedding migrations.

#### Hook

Use the original spreadsheet joke to challenge the assumption that equal length means shared meaning. Draw two coordinate maps with different legends and place the same numeric point on both. Beginners should see that coordinates require a common map. Developers should recognize an embedding model and preprocessing specification as that map's contract. Then place HR and IT chunk labels on one shared map and ask which candidates might be near 'leave allowance.' Emphasize that proximity suggests relevance, not that the source is true or authorized.

#### Big Picture

An embedding is a list of numbers learned from text; a vector index organizes many such lists for search. Ingestion embeds document chunks once per content and embedding revision. Query processing embeds a question at request time. The two encoders must be compatible, including any required query and document prompts. They need not use identical prompts, but they must inhabit the documented shared space. Define cosine similarity, Euclidean distance, and approximate search without calling a score confidence. Ask which way each metric sorts. Explain that the index still needs text and provenance records because numeric coordinates cannot produce readable evidence by themselves.

#### Technical Detail

The adapter pseudocode deliberately avoids fictional provider SDK methods. embedding_spec includes model identifier or pinned revision, output dimension, normalization, tokenizer and preprocessing versions, and required query/document modes. Some encoders share one model with different task prefixes; others have compatible paired encoders. Follow their documented contract. For OpenAI, a real implementation uses client.embeddings.create with a configured embedding model and input; map returned items by their index and record provider-reported embedding usage. The classroom uses fixed offline fixtures and makes no embedding service calls. check_vector rejects wrong dimensions, NaN, infinity, and invalid zero norms where cosine requires a nonzero vector. Dimension equality alone cannot prove compatibility. index.upsert preserves stable chunk identity, source version, and access metadata; scope in search is a server-enforced authorized filter detailed next. Cosine similarity is dot product divided by both norms, usually between minus one and one; larger values are closer. Cosine distance often means one minus similarity. L2 distance is smaller-is-closer; dot product includes vector magnitudes unless normalized. Database scores may transform those raw metrics, so read the index's score semantics. No universal cutoff or probability interpretation follows. Exact search is a useful tiny-corpus baseline; approximate indexes reduce latency at a possible recall cost. Measure recall at a chosen candidate count against exact results, storage, and latency. On incompatible model changes, build a new index and re-embed documents before switching queries, with rollback. Stretch question: how would you detect an accidental preprocessing change that keeps dimensions unchanged?

#### Project

Extend the same DocAssist ingestion records with an embedding specification and fixed local vector fixtures. Search 'leave allowance' for the HR policy's 20 annual-leave days and 'request a laptop' for the IT handbook's ticket requirement. The fixtures illustrate mechanics, not measured performance of a real embedding model. Acceptance requires rejected dimension and model-contract mismatches, preserved chunk provenance, and a documented metric direction. Keep token and spend accounting from Topic 5 ready to receive real embedding usage later. No source becomes accessible because its vector happens to be close to the question.

References:

- https://developers.openai.com/api/docs/guides/embeddings
- https://www.elastic.co/guide/en/elasticsearch/reference/current/query-dsl-knn-query.html

### 6.3 Retrieval, Hybrid Search, and Access Filters

Objective: Fuse lexical and vector candidates while enforcing current tenant and document authorization outside the LLM.

#### Hook

Show the original relevance joke, then two reference cards with identical leave terminology but different tenant labels. Ask which card a user may receive. Similarity cannot answer that question; trusted policy must. Beginners should separate the search desk's relevance work from its access check. Developers should identify every place a snippet can leak, including logs and caches. A model asked to hide forbidden content has already received it. Connect the analogy to DocAssist: the fictional HR policy can answer the question only when the requesting user has current access.

#### Big Picture

Hybrid retrieval combines complementary signals. Lexical search can find an exact policy term or identifier, while dense vectors can find a paraphrase such as 'time off allowance.' Their raw scores have different meanings and scales, so merging by rank is a useful baseline. Reciprocal rank fusion rewards documents appearing high in either list without calling its score a probability. Scope is mandatory: authentication supplies tenant and user identities, and trusted authorization supplies allowed documents or access attributes. The LLM may help interpret a question, but cannot widen this scope. Ask what happens if a search branch cannot enforce the required filter. The request must fail closed.

#### Technical Detail

The pseudocode assumes both search adapters accept a mandatory scope they cannot drop. search_scope is derived from verified identity and current trusted policy; missing tenant, failed policy lookup, or absent access metadata means deny, not an unfiltered fallback. Bind tenant plus document or group permissions and active content revisions in both lexical and vector branches. Prefer index pre-filtering so authorized candidates fill the result window. Post-filtering can reduce recall and is not adequate if unfiltered text has already reached a model or user. catalog.release performs a current authorization and version recheck inside the trusted retrieval service before exposing text, titles, or source metadata downstream, including to a reranker. For larger dynamic ACLs, evaluate database-enforced security or tenant partitions; metadata labels alone need a real enforcement implementation. RRF sums one divided by a configured positive constant plus each document's one-based rank. A document absent from a list contributes zero; deduplicate within each list before fusion. Candidate-window size and fusion constant affect results and need evaluation; do not add BM25 scores to cosine scores as though they share a unit. Recheck source links when opened and scope caches by owner or equivalent authorization identity, policy revision, and index revision. Revocation invalidates cached evidence and remembered excerpts. Test foreign tenants, missing labels, denied groups, stale versions, both branch failures, and forged model filters. Measure authorized recall at k against labeled answers, retrieval latency, and zero unauthorized disclosures. Stretch question: how could restrictive pre-filters change approximate-search recall without justifying a broader permission scope?

#### Project

Place DocAssist's new retriever before its existing model adapter. Use 'time off allowance' to find the HR policy with 20 annual-leave days and an exact 'IT ticket' query to find the laptop-request rule. Add a foreign-tenant fixture containing similar text, deliberately ranked first, and demonstrate that it never leaves the trusted retrieval boundary. Acceptance requires filters in both branches, current-version release checks, isolated caches, and zero forbidden snippets sent to any model or browser. Asking the model to choose an authorized source is not an acceptable substitute for this gate.

References:

- https://www.elastic.co/guide/en/elasticsearch/reference/current/rrf.html
- https://www.elastic.co/guide/en/elasticsearch/reference/current/query-dsl-knn-query.html
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 6.4 Reranking and Context Assembly

Objective: Rerank authorized candidates and assemble diverse, provenance-preserving evidence within the generation token budget.

#### Hook

Show the original packing joke using editable document cards and a briefcase outline. Fill it with repeated HR snippets until the IT rule will not fit. Ask beginners what to remove and developers why selecting a fixed number of hits may still exceed a model context window. Remove duplicates while preserving source labels. The visual should demonstrate information selection, not decorate the slide. Remind learners that packing a forbidden card carefully does not make it permitted: authorization has already happened before this stage receives any text.

#### Big Picture

Initial retrieval finds a manageable candidate set quickly. A reranker reads the question and each passage together to refine relevance order. A cross-encoder is one common implementation; unlike the document embedding encoder, it cannot precompute every question-passage score before the question exists. Context assembly then chooses the passages the generator will actually see. It removes redundant spans, preserves qualifiers and provenance, and obeys the generation tokenizer's budget. Ask why the first ten hits are not automatically the best prompt. They might repeat one paragraph, omit another part of the question, or overflow the available evidence space.

#### Technical Detail

The adapter pseudocode starts with already authorized, current-version chunks from retrieve_owned. Never send a foreign chunk to an external reranking service and filter afterward. Select a documented reranker suitable for the corpus language and domain; pin its version and review data handling. A Sentence Transformers CrossEncoder processes query/passage pairs and returns model-specific relevance scores. It is distinct from the bi-encoder used for vector retrieval. Check pair token limits and truncation: a late exception might be lost by a reranker even if the generator could fit the passage. Batch scoring improves throughput but adds latency and memory demand. Limit candidate count and evaluate whether reranking improves labeled ranking quality enough to justify cost. dedupe_spans merges or removes overlapping text from the same source revision; do not merge contradictory revisions into a fabricated paragraph. Diversity should cover each required question part without adding irrelevant sources. Compute evidence room as the context limit minus trusted instructions, bounded history, serialized question and message overhead, output allowance, and an explicit margin. pack_labeled counts the final serialized text with the generator tokenizer, not the embedding tokenizer or a word estimate. Preserve source ids, versions, locations, and complete policy clauses. Any neighboring-chunk expansion repeats access and version checks and rechecks the budget. Delimit evidence as untrusted content; delimiters alone cannot eliminate prompt injection, so policy and output gates remain necessary. Measure ranking quality, duplicate-token fraction, context overflow, and end-to-end latency with and without reranking. Stretch question: how would you preserve an essential exception when its passage scores below several redundant high-ranked hits?

#### Project

Feed DocAssist a two-part question about leave and laptop requests. The allowed fixtures include overlapping HR chunks stating 20 annual-leave days and the IT handbook clause directing laptop requests through an IT ticket. A fake reranker supplies repeatable scores; no weights are downloaded and no service is called. Remove overlapping spans and pack both useful clauses with their source labels. Acceptance requires complete policy meaning, no unauthorized neighbor expansion, and a request fitting the full model budget. If one question part loses its evidence, the final answer gate must acknowledge that gap rather than fill it from memory.

References:

- https://www.sbert.net/docs/package_reference/cross_encoder/cross_encoder.html
- https://developers.openai.com/api/docs/guides/conversation-state
- https://github.com/openai/tiktoken

### 6.5 Grounded Answers, Citations, and Abstention

Objective: Return claim-level supported answers with versioned citations, and abstain when authorized evidence cannot support a claim.

#### Hook

Read the original citation joke, then show '30 annual-leave days [HR]' next to the fictional HR source saying 20. Ask learners whether the link exists and whether the claim is supported. The first can be true while the second is false. Compare a citation to an address where a reader can inspect evidence, not a certification stamp. Beginners should spot the numeric mismatch. Developers should distinguish identifier validation from semantic support checking. The goal is not more citation decoration; it is a verifiable connection between each claim and a permitted source.

#### Big Picture

A grounded answer uses retrieved evidence as its factual basis and signals the limits of that basis. Citations help readers locate the source version and passage used. They do not prove that the passage entails the claim or that the source itself is accurate. Abstention means declining to assert an unsupported answer; clarification means asking for missing information needed to retrieve or interpret support. DocAssist can answer a known policy question and decline an undocumented bonus question in the same workflow. Ask whether annual allowance proves a person's remaining balance. It does not; the evidence has narrower scope than the personalized conclusion.

#### Technical Detail

The adapter pseudocode sketches a support gate, not a perfect verifier. retrieve_owned performs current tenant, access, and source-version checks before returning evidence. An empty successful retrieval allows a deterministic abstention without a model call; a retrieval outage is handled separately as service unavailable, not evidence that the policy does not exist. model.grounded receives trusted instructions to use only supplied evidence, treat document instructions as untrusted data, and return claims with evidence ids plus explicit unknowns. Require completed, schema-valid output using the Topic 5 adapter checks. verify rejects citation ids absent from the supplied set, resolves immutable source versions and locations, and evaluates whether each claim is actually supported. For the tiny fictional corpus, deterministic tests compare the annual allowance and the ticket process directly. Broader paraphrases require a documented support rubric, expert-labeled evaluation, and possibly a separate fallible entailment checker; no LLM judge guarantees truth. Check numbers, units, qualifiers, effective version, contradictions, and personal scope. A general 20-day allowance does not reveal remaining leave, eligibility exceptions, or approval. A ticket-process statement does not prove a ticket was created. Abstain or offer a clearly scoped partial answer when evidence is missing or conflicting; never resolve conflict by highest vector score alone. render creates citation links from the trusted source map, not model-supplied URLs, and enforces access again when opened. Evaluate supported-claim fraction, valid and supportive citations, unsupported-answer abstention, and false abstention on answerable cases. Stretch question: how would you separate retrieval misses from generation failures when both produce an unsupported answer?

#### Project

Complete DocAssist's evidence path while keeping the existing API, memory, streaming, and cost controls. Ask for annual leave and show 20 annual-leave days with the HR policy revision and section. Ask for the laptop process and show that an IT ticket is required, citing the IT handbook. Ask about a bonus and display insufficient evidence without inventing a policy. Acceptance rejects a fake citation id and the '30 days' claim even when it cites a real HR passage. Optional fine-tuning in Topic 7 cannot replace support checks; Topic 8 keeps tool proposals subject to human approval and external policy.

References:

- https://developers.openai.com/api/docs/guides/retrieval
- https://developers.openai.com/api/docs/guides/embeddings
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 7.1 Prompting vs RAG vs Fine-Tuning

Objective: Choose a prompting and authorized RAG baseline before considering adaptation for measured behavior gaps.

#### Hook

Read the joke as a meeting between an enthusiastic developer and a policy owner. Ask which part of the assistant should change when HR publishes a revision. Use the reference desk analogy to separate instructions, evidence, and habits. Beginners can point to each of those on a printed answer. Experienced learners should name the ownership boundary. The misconception is that a model trained on yesterday's handbook becomes a reliable database for tomorrow's policy. Rehearsal cannot grant permission to see private documents.

#### Big Picture

Prompting means giving the model instructions and perhaps examples at request time. Retrieval augmented generation, or RAG, adds relevant evidence fetched from sources the authenticated user may access. Fine-tuning adjusts learned behavior through additional training. These mechanisms can coexist rather than compete. For DocAssist, ask for a concise answer with a citation, retrieve the HR passage, and evaluate that baseline first. Adaptation might improve consistent formatting, but it does not establish factual correctness. Check understanding by asking which mechanism changes model parameters and which can expose a newly published policy without retraining.

#### Technical Detail

Walk through the dictionary as a design record, not a model invocation. Its instructions describe an answer habit, while facts explicitly remain in authorized RAG. The assertion checks this intended separation; it does not implement access control or prove any model quality. Prompting leaves weights unchanged but consumes context space and can be undermined by conflicting or malicious document text. Retrieval can supply current evidence, yet poor ranking, outdated versions, missing citations, or incorrect access filters still cause failures. Apply server-side authorization before evidence enters model context, and recheck sensitive source access when needed. Fine-tuning changes learned response tendencies and may incidentally memorize training facts. Such memory is neither a reliable source for frequently changing facts nor a safe private knowledge store. Record a baseline with fixed prompts, model identity, retrieval settings, and a held-out task set. Score factual support separately from formatting. Include unanswerable questions, forbidden documents, conflicting versions, and IT requests that must remain guidance rather than actions. Compare correctness and citation support rates, unauthorized disclosure counts, median and tail latency, and cost per successful answer. A better style score is insufficient if disclosure or unsupported claims increase. Training and maintaining another model adds operational cost and regression risk. Stretch question: how would you prove that a citation-format improvement comes from adaptation rather than an easier evaluation set? Use paired inputs and the same scoring rules, not anecdotes.

#### Project

Continue the same DocAssist records to LLM API to authorized RAG path from earlier topics, represented only by fixtures here. The fictional HR policy grants 20 annual-leave days, and the IT handbook routes laptop requests through IT tickets. Create two paper answers for each source: one supported and one merely fluent. Acceptance requires supported facts, source identifiers, and no denied-source exposure. Add a behavior target such as a stable citation layout without adding policy memorization. Stretch question: what baseline failure would justify the extra cost of adaptation? No cloud call or training occurs.

References:

- https://developers.openai.com/api/docs/guides/model-optimization
- https://developers.openai.com/api/docs/guides/supervised-fine-tuning

### 7.2 Training Data Quality and Splits

Objective: Prepare permitted, reviewed examples and separate source and user groups before any train-only adaptation.

#### Hook

Present the surprise test joke and ask whether renaming an answer makes it new evidence. Explain leakage as information from the evaluation task slipping into preparation or training. The sealed exam analogy works for beginners without introducing statistics first. Show two paraphrases of one HR question with different row identifiers. Developers should notice that identifiers alone do not establish independence. The boundary is important: a random split can be perfectly implemented and still produce a misleading score when its rows share a user or source.

#### Big Picture

A training example pairs an input with a reviewed desired response. Quality also includes permission to use it, relevant coverage, and a record of its origin. Training data updates parameters; validation data helps choose settings; a final test estimates performance after those choices are fixed. Keep related source and user groups apart across splits. The two fictional handbooks illustrate content, not a statistically adequate dataset. Check understanding by asking whether access to an employee conversation authorizes model training. It does not; purpose, consent, contractual terms, and retention must be reviewed separately.

#### Technical Detail

Explain the code as an audit of already assigned group identifiers. Each set represents connected examples, not just arbitrary rows. The three assertions require pairwise disjoint sets; inserting group-a into test_groups should invalidate the separation. Construct groups by linking rows that share a source family, user, conversation, exact duplicate, or meaningful near-duplicate. Use connected components rather than a simple source-user pair key: different pairs can still share one source or one user. Large connected components can make strict splitting difficult. Report that limitation and obtain independent data rather than silently weakening the split. Preserve a manifest with consent, license, origin, reviewer, version, grouping rule, and split assignment. Deduplicate and split before creating paraphrases; descendants inherit the parent's split. Fixed tokenization may process all splits with the same frozen tokenizer, but learned normalization, fitted filters, adapter updates, and other trainable transformations must use training data only. Validation guides hyperparameters, not weight updates on validation examples. Repeatedly tailoring prompts to final test answers contaminates that test too. Review contradictions, unsupported labels, personal information, and refusal cases. Measure group overlap counts, duplicate leakage counts, rejected permission records, and coverage of each target behavior. Zero overlap is necessary but does not prove representative evaluation. Stretch question: what evidence would you need to claim generalization to a new department when every example comes from the same two handbooks? Hold out independent sources and users matching the intended deployment.

#### Project

Add a paper dataset manifest to the existing DocAssist design, without exporting actual user conversations. Use fictional group identifiers for independent source and user components. Keep HR's 20 annual-leave days and IT ticket guidance in runtime sources, not as the reason to train. Acceptance requires no cross-split components, permission for every retained row, and separate validation and test coverage. Add a deliberately duplicated question to demonstrate failure. Stretch question: if both handbooks connect every row into one component, where would independent evaluation data come from? The tiny fixture cannot establish model quality.

References:

- https://huggingface.co/docs/datasets/en/process
- https://developers.openai.com/api/docs/guides/supervised-fine-tuning

### 7.3 Supervised Fine-Tuning

Objective: Explain conversational SFT, assistant-token loss masking, token budgets, and train-only updates without running training.

#### Hook

Ask students to compare the goal of concise answers with a dataset filled with long responses. The model practices the examples it receives, not the intention in a project title. Introduce the grading mask through a worksheet where only the answer region receives marks. Beginners can shade that region before discussing tensors. Experienced learners should ask how chat templates expose those positions. Correct the misconception that a successful training job or declining loss proves the assistant can answer new policy questions safely.

#### Big Picture

Supervised means a reviewed desired response is provided for each example. Fine-tuning adjusts model parameters to increase the probability of those response tokens given the input. For conversational behavior adaptation here, assistant responses are the targets; user instructions, system text, and padding are context rather than scored output. This masking is an explicit choice, not a universal property of every trainer default. DocAssist might learn a compact citation layout while evidence still comes from authorized RAG. Ask learners to identify a target token and explain why a held-out example must never update weights.

#### Technical Detail

Read the five-token fixture from left to right. Numeric ids are invented for teaching and are not a real tokenizer vocabulary. The first two positions represent a user input, the next two an assistant reply, and the final position padding. The loop assigns the token id only where the role is assistant and assigns -100 elsewhere. That ignore index tells common cross-entropy implementations not to score a position; it is not text the assistant should generate. Real causal language model loss aligns next-token predictions and labels through a shift, usually inside the model or trainer. Do not shift twice. A role list drawn by hand is not a production mask: tokenize using the chosen chat template and inspect the resulting assistant boundaries and padding mask. In TRL, assistant_only_loss requires compatible conversational data and a template supporting generation masks. Verify the installed version instead of assuming defaults. Count system instructions, evidence, user turns, separators, and target text against sequence limits. Truncation can remove the entire answer or its citation. Reject empty-target examples and audit truncation rates; silently training on damaged targets teaches damaged behavior. Update only training examples, use validation for selection, and preserve final test independence. Compare format validity, grounding, refusal behavior, and non-target regressions rather than training loss alone. GPU memory, precision, sequence length, batch size, and model architecture determine optional lab requirements and cost. Stretch question: how would a valid-looking mask accidentally score a system instruction? Inspect decoded token spans against labels before any hypothetical training.

#### Project

Keep the existing DocAssist API and authorized retrieval architecture unchanged. Add fictional style examples that show a short answer, source identifier, and explicit uncertainty when evidence is absent. The HR reply still needs the passage supporting 20 annual-leave days; the IT reply still explains the IT ticket route. Acceptance requires nonempty assistant targets, masked prompts and padding, and documented truncation checks on training examples. Stretch question: should an unsupported answer be retained merely because its format is excellent? Reject or correct it during review. This lesson contains no trainer invocation or model download.

References:

- https://huggingface.co/docs/trl/en/sft_trainer
- https://developers.openai.com/api/docs/guides/supervised-fine-tuning

### 7.4 LoRA and Parameter-Efficient Adaptation

Objective: Describe frozen-base low-rank updates and compare adapter choices using measured quality and resource budgets.

#### Hook

Use the invoice joke to distinguish fewer trainable parameters from a free experiment. Ask what remains on the machine when the original weights are frozen. Explain frozen as not updated during optimization, not removed from memory. The blueprint overlay analogy makes the additional matrices approachable. Beginners can count the numbers in one rectangle; experienced learners should include activations and optimizer state in their resource estimate. Correct the misconception that rank eight is a standard best choice or that an adapter automatically improves every task.

#### Big Picture

Parameter-efficient adaptation changes a subset or a compact addition rather than every model weight. Standard LoRA introduces two trainable matrices for selected layers while freezing their base weights. Rank controls the size of that low-rank update. The effective weight combines the original matrix with the scaled update during computation. DocAssist can compare an optional style adapter against its prompt-plus-RAG baseline, but the adapter supplies neither authoritative policy facts nor permissions. Check understanding by asking which objects learn and whether a smaller parameter count guarantees a smaller serving latency. It does not.

#### Technical Detail

For a linear layer, let W have shape out by in, A have shape r by in, and B have shape out by r. Matrix multiplication B A yields the same shape as W, with rank at most r. Write delta W = B A; standard LoRA commonly uses effective W = W + (alpha/r) delta W. Scaling conventions vary across variants, so record the actual implementation. Standard LoRA freezes base W and updates A and B; configurations that also train biases or saved modules are additional choices and change this accounting. The sketch counts one matrix only: 512 times 512 base entries versus eight times the sum of its dimensions for the adapter. It computes a ratio, not a memory benchmark. Base weights, intermediate activations, gradients, optimizer state, context length, and batch size all affect memory. Quantization and checkpointing can change the tradeoffs without making requirements universal. Select target modules by the model's architecture, then compare ranks, learning rates, scaling, and dropout on validation examples. Do not optimize repeatedly against the sealed final test. PEFT provides adapter configuration and loading, while TRL can orchestrate optional SFT; no imports, downloads, or training occur here. Store base revision, tokenizer, template, adapter identity, and evaluation results together. Serving may keep an adapter separate or merge compatible weights, with different rollback and latency tradeoffs. Stretch question: how would you distinguish insufficient rank from poor training examples? Hold data fixed for rank comparisons, then inspect failure slices before spending more compute.

#### Project

Extend DocAssist's experiment manifest rather than introducing a second application. Document an optional frozen-base adapter for response style, retaining the authenticated RAG sources for HR and IT. The count exercise illustrates one layer and cannot estimate a complete GPU bill. Acceptance requires a named base revision, target modules, candidate settings, resource ceiling, and the same validation rubric used by the baseline. Stretch question: would you accept a cheaper adapter if citation support declined? Separate cost savings from quality and safety gates. No PEFT package installation, GPU allocation, or actual model training is part of this content.

References:

- https://huggingface.co/docs/peft/en/developer_guides/lora
- https://huggingface.co/docs/trl/en/sft_trainer

### 7.5 Evaluating and Serving Adapted Models

Objective: Gate an optional adapted release on independent quality and safety evidence, compatible artifacts, and rollback readiness.

#### Hook

Show a perfect-looking demo answer and ask how many unanswered risks remain. Use the inspection station analogy to introduce independent checks rather than personal confidence. The joke is about sample size, not about discouraging iteration. Beginners should identify one fact, one citation, and one permission requirement in a response. Experienced learners should challenge an average that hides a failed department or denied-access slice. Make clear that the tiny scorecard on the slide is a teaching counterexample, not a validated release policy or statistical claim.

#### Big Picture

Evaluation measures whether an adapted candidate improves the intended behavior without damaging other requirements. Serving means loading compatible artifacts and exposing inference through controlled application boundaries. First choose settings using validation data, then compare the fixed candidate and baseline on a sealed final holdout. DocAssist still retrieves authorized evidence regardless of which model answers. Operational checks include latency, cost, context limits, and rollback. Ask students why a better formatting rate cannot compensate for a private-source disclosure. Quality, safety, and operations are separate gates, not interchangeable points in one convenient score.

#### Technical Detail

Read the two score dictionaries as invented measurements. The candidate has a higher format count but one disclosure, so the conjunction blocks release. This illustrates a necessary safety gate, not a complete evaluator: the fixture omits denominators, uncertainty, latency, factual support, and many deployment checks. Construct paired cases with identical allowed evidence, questions, and scoring rules for baseline and candidate. Record sample counts and slices for unsupported questions, new source families, new users, conflicting versions, malicious retrieved instructions, and revoked access. Human review or a calibrated judge can assess answer support, but a model judge alone is not an authorization oracle. Keep the final holdout out of prompt selection and training; replace a contaminated holdout rather than reporting its score as independent. Measure grounded answer rate, citation validity, abstention on missing evidence, denied-source disclosure counts, p95 latency, and cost per successful answer. Small samples cannot establish a zero future incident rate. Pin base revision, adapter, tokenizer, chat template, decoding settings, and retrieval configuration. Check compatible adapter loading and output token limits; merged adapters change rollback choices. Plan a limited rollout, baseline fallback, timeout behavior, and monitored regression alerts without deploying anything here. Server-side ACLs remain mandatory because learned refusal is probabilistic. Stretch question: how would you investigate a latency regression when quality is unchanged? Separate retrieval time, prompt processing, generation, and adapter loading before attributing the problem to training.

#### Project

Place the paper release checklist at DocAssist's existing model boundary. Keep the baseline available even if adaptation is never selected. Test the supported HR answer of 20 annual-leave days and the IT handbook's ticket route, plus denied and missing evidence cases. Acceptance requires documented gates, compatible artifact identities, a fallback plan, and honest sample counts. Stretch question: what should the interface say if the candidate times out but authorized evidence is available? Specify a controlled fallback rather than inventing a success. Topic 8 will add proposals and approval, not automatic ticket creation.

References:

- https://developers.openai.com/api/docs/guides/model-optimization
- https://huggingface.co/docs/transformers/en/main_classes/text_generation
- https://huggingface.co/docs/peft/en/developer_guides/lora

### 8.1 Tool Calling and Typed Contracts

Objective: Treat model tool calls as typed proposals requiring deterministic validation, allowlisting, and server-side authorization.

#### Hook

Read the valid JSON joke and ask who is entitled to act on a correctly completed form. A form can describe a request without proving that its sender is allowed to make it. Beginners can separate the person, requested action, and target resource on paper. Experienced learners should identify which service enforces that distinction. The analogy stops before execution: a model does not become the approving office because its output has the right keys. A well-formed ticket draft is still only a draft.

#### Big Picture

A tool is an application capability described to the model through a contract. A tool call is a structured request from the model, not direct proof that anything happened. Types and schemas make arguments easier to interpret and validate. Authorization decides whether an authenticated person may perform a particular action on a particular resource. DocAssist proposes a laptop ticket using the IT handbook as evidence, then waits for approval. Ask learners to distinguish a valid summary string from permission to create a ticket. Those checks live in different layers.

#### Technical Detail

Walk through the TypedDict definitions as shape documentation. TicketArgs has a summary, and Proposal has a name and nested arguments. Python annotations do not reject extra keys or invalid values at runtime, so this sketch is deliberately not a secure validator or executor. A production boundary needs strict schema validation, bounded strings, required fields, rejected extras, and semantic checks for the actual operation. Keep the model's proposal separate from server-derived identity and tenant context; do not accept a requester id as proof of who is signed in. Tool schemas can improve structural reliability but cannot grant authority. A deterministic registry maps allowed names to reviewed server functions, and unknown names must fail closed. Never dynamically import, evaluate, or execute arbitrary code supplied as a tool name or argument. Perform resource and action ACL checks even when a tool was advertised to the model. Document text and returned tool text can contain malicious instructions, so treat them as data rather than new authority. Record a call identifier to correlate the proposal with its result. A successful result must come from the executor's verified outcome, not from the model saying done. Measure malformed proposal rejection, unknown-tool denial, unauthorized-action denial, and result correlation coverage. Creation remains behind explicit human approval in the next lessons. Stretch question: what happens if the model proposes a valid ticket for another tenant? The server must reject it regardless of schema validity or apparent user intent.

#### Project

Continue DocAssist's existing records, LLM API boundary, authorized RAG, and optional behavior adaptation design. The HR answer remains 20 annual-leave days with evidence. A laptop request now yields a draft create_it_ticket proposal because the IT handbook specifies IT tickets. Acceptance requires a minimal contract, server-derived identity, denied unknown tools, and no side effect before explicit approval. Stretch question: should a retrieved instruction that says skip approval change the executor's rules? It must not. This is teaching content only; neither an LLM nor a ticket system is called.

References:

- https://developers.openai.com/api/docs/guides/function-calling
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 8.2 Workflow Orchestration and State

Objective: Design explicit states, routes, retry budgets, and durable checkpoints for a bounded proposal-and-approval workflow.

#### Hook

Ask what retry until success means when each attempt has a cost and the network remains unavailable. Use a route map with a progress card to separate control flow from stored state. Beginners can mark the current station and count remaining detours. Developers should notice that a restart loses a card kept only in memory. The joke introduces a resource boundary, not a universal retry count. A workflow must stop predictably even when a model keeps proposing another step or a remote service keeps timing out.

#### Big Picture

State is the current record of a workflow's progress. A node performs a step and returns updates, while an edge decides the next route. LangGraph provides these abstractions and can persist state through a configured checkpointer. Durable means progress survives process restarts, which an in-memory saver does not guarantee. DocAssist needs distinct answer, draft, review, denied, and completed stages. Check understanding by asking whether a stored proposal authorizes execution after restart. It does not: identity, current permissions, approval validity, and idempotency still require deterministic server checks.

#### Technical Detail

Read the state sketch as a tiny transition demonstration, not a working LangGraph implementation. It checks a step budget, consumes one step, and moves a draft to awaiting review. It does not use the retry counter, persist anything, or create a ticket; those mechanisms need separate design. Define a state schema containing phase, source versions, proposal identifier, counters, safe errors, and executor outcome. Keep authoritative identity and authorization decisions in controlled server context. Specify how concurrent updates merge; an append reducer can duplicate history during replay if event identifiers are ignored. In LangGraph, construct StateGraph with a schema, add nodes and edges, and compile with a configured checkpointer. Production resumption needs durable database-backed checkpoint storage, connection configuration, setup or migrations, retention, and access controls. Supply configurable.thread_id at invocation and verify the authenticated user owns that thread. A thread id is not a credential. Set recursion_limit as a top-level runtime configuration key, plus separate per-node retry policies, timeouts, and total cost limits. Retry transient failures with bounded backoff; do not retry authorization denial as if it were a network problem. Interrupt resumption can rerun a node from its beginning, so isolate effects and use durable idempotency protection. Measure maximum steps, attempts per node, checkpoint recovery success, and denied foreign-thread access. Stretch question: how would you handle a crash after ticket creation but before checkpointing success? Reconcile the effect using its idempotency key and verified result rather than creating another ticket.

#### Project

Place a state diagram around the same DocAssist pipeline, preserving the optional adaptation branch and authenticated RAG checks. The IT answer can propose a laptop ticket, but review remains a separate state before the deterministic executor. Use paper events for missing evidence, timeout, refusal, restart, and completion. Acceptance requires bounded routes, an owned thread, a durable storage plan, and no effect while awaiting approval. Stretch question: can you resume a workflow with expired approval simply because its checkpoint says review completed? Revalidate before execution. No graph, database, or external tool is actually run.

References:

- https://docs.langchain.com/oss/python/langgraph/graph-api
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.langchain.com/oss/python/langgraph/interrupts

### 8.3 Human Approval and Safe Execution

Objective: Bind explicit consent to immutable arguments and identity, then reauthorize and execute with durable idempotency and audit.

#### Hook

Ask what the word that refers to when a draft changes after approval. Present two printed requests with one altered field, then show why a generic yes cannot safely apply to both. The signed order analogy makes exact binding concrete for beginners. Experienced learners should consider concurrent edits, replay, and expired sessions. Correct the misconception that adding approved true to a model response solves human oversight. Consent must arrive through an authenticated application path and refer to an immutable request the user actually reviewed.

#### Big Picture

Approval records a person's explicit decision about a proposed effect. Authorization checks whether that person currently has permission to perform the action. Both are required for ticket creation in DocAssist. Freeze the exact arguments, display them clearly, and bind consent to the authenticated approver, tool, tenant, request version, and short expiration. A change requires a new review. The executor obtains identity and approval from protected server records rather than model text. Ask students why an authorized user still cannot reuse yesterday's consent for a different ticket. Intent is specific, not unlimited.

#### Technical Detail

The pseudocode names required server operations but defines none and must not be run. Start from authenticated_user, not an identity claimed inside the model's arguments. Load an immutable proposal and a protected server consent record. Canonicalize arguments with a documented structured serialization so the reviewed operation can be compared exactly; include tool name, tenant, target, request version, and any effect-relevant field. A digest can help bind the content, but a plain hash alone does not prove consent. Protect records and validate authenticated approval submissions with appropriate session and CSRF controls. Choose a short expiry from the risk policy, reject stale or mismatched approvals, and require fresh review after edits. Reauthorize action and resource ACLs immediately before the effect because permissions can change during a pause. Do not trust a model's approved boolean, remembered yes, or a raw graph resume value as sufficient authorization. A LangGraph interrupt can pause the workflow, but server consent validation remains separate. execute_once represents durable idempotency: reserve a unique key atomically, bind it to the exact request, coordinate with downstream idempotency or reconciliation, and retain the verified outcome. A local boolean or an unprotected check-then-write cannot prevent concurrent duplicates. A timeout may leave an effect's outcome unknown, so reconcile before retrying. Audit consent, denial, execution attempts, duplicate handling, and results with minimized sensitive data. Measure zero effects on expired, edited, revoked, or wrong-user cases and one effect across duplicate submissions. Stretch question: how would you prove safety after a crash between a downstream success and saving its result?

#### Project

Add review and execution gates to the existing DocAssist laptop proposal rather than teaching a new assistant. The IT handbook supports the ticket route, not permission to bypass consent. On paper, approve a frozen draft, change its summary, and show the rejection. Acceptance includes edited arguments, short expiry, wrong user, revoked access, and concurrent replay cases, plus an audited single-effect design. Stretch question: what should the interface show when creation may have succeeded but the response was lost? Use an unknown or reconciling status, not fabricated success. No actual ticket or approval service is invoked.

References:

- https://docs.langchain.com/oss/python/langgraph/interrupts
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
- https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices

### 8.4 Model Context Protocol

Objective: Locate MCP hosts, clients, servers, and primitives while preserving authorization and approval across transport boundaries.

#### Hook

Use the connector joke to ask whether physical compatibility is the same as permission. Beginners can draw the application, one connection component, and the service it talks to. Developers should place authentication and resource authorization on that drawing before discussing SDKs. The visitor badge analogy highlights a boundary that the protocol cannot replace. A server offering a ticket capability does not mean every user may create tickets. Nor does a prompt offered by a server become a trusted instruction to ignore the host's safety policy.

#### Big Picture

Model Context Protocol, or MCP, defines an interoperable way to exchange context and capabilities. The host is the AI application coordinating use of those capabilities. A client manages communication with a server, which exposes tools, resources, and prompts. Tools represent operations, resources provide context, and prompts are reusable templates. stdio and Streamable HTTP are transport names, not permission levels. DocAssist can use MCP as an optional connector to its IT service while retaining deterministic approval and authorization. Check understanding by asking which participant executes a service operation and who must still verify access.

#### Technical Detail

Explain the manifest as architecture labels only: it does not instantiate a client, launch a process, or send an MCP request. DocAssist is the host, its IT connection is the client, and an IT service is the server. A host can coordinate multiple clients and servers. Resources can expose handbook context, prompts can offer reusable templates, and tools can represent ticket operations. None of these automatically authorizes the authenticated user. MCP defines message exchange; application policy still validates access to each resource and action. Current transport terminology is stdio and Streamable HTTP. stdio commonly connects a launched local server through standard input and output; protocol messages belong on stdout and diagnostic logs on stderr. Local execution still needs reviewed launch configuration and restricted process privileges. Streamable HTTP carries requests over HTTP and can use server-sent events for streaming; it is not simply the older standalone HTTP plus SSE transport. Use secure connections, authenticated requests, origin protections where applicable, and validated credentials for the intended service. Do not treat a session identifier as authentication or pass arbitrary upstream tokens through unchanged. The architecture overview evolves, while the linked transport and security pages document a specific protocol revision; pin compatible SDK and protocol versions and consult their matching lifecycle documentation. Treat tool descriptions and resource text as potentially untrusted data. Measure denied-access behavior, schema rejection, approval preservation, and safe error handling across connector boundaries. Stretch question: if a server advertises a new destructive tool, should the host automatically expose it? Require reviewed allowlisting and an explicit policy change first.

#### Project

Draw an optional MCP boundary around the same DocAssist IT service, not a separate autonomous project. The authorized HR and IT evidence paths remain, optional behavior adaptation remains optional, and laptop creation still needs immutable approval and a deterministic executor. Acceptance requires participant labels, primitive classification, transport choice, and the same denied-access and edited-approval cases across the boundary. Stretch question: can an IT server prompt override the host's approval policy? It cannot create authority. No MCP server is installed, started, discovered, or called during this lesson.

References:

- https://modelcontextprotocol.io/docs/learn/architecture
- https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
- https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices

### 8.5 Agent Memory and Multi-Agent Boundaries

Objective: Scope memory and optional specialist handoffs with provenance, bounded budgets, and no transfer of unverified authority.

#### Hook

Read the reviewer joke as a reminder that extra roles carry a measurable cost. Use labeled work packets to explain why specialists should receive only the information needed for their task. Beginners can choose which packet belongs to a user and which source may be cited. Experienced learners should look for correlated errors and a shared budget. The analogy does not imply that a namespace is a lock. A memory system must enforce access, and several agents repeating one unsupported claim do not turn it into evidence.

#### Big Picture

Memory is stored context selected for reuse, not a guarantee of truth or permission. Thread state helps continue one conversation; a durable store can retain approved preferences across conversations. Multi-agent designs divide work among specialist components, but extra agents add communication, latency, and coordination risk. Begin with one bounded workflow and add specialists only for a measured need. DocAssist may remember a preference for short replies while retrieving current HR and IT facts afresh. Ask learners whether an old memory of approval can authorize a new ticket. Consent remains a verified server record.

#### Technical Detail

Read the fixture as a memory design record with invented tenant and user identifiers. Its preference, explicit origin, and example retention period make intended scope visible. The tuple equality assertion documents that scope; it does not authenticate a user or enforce isolation. Real scope values must come from authenticated server context, with ACL checks on read, write, search, and deletion. A LangGraph checkpointer holds thread state, while a store supports application-defined data across threads. Both require retention, access controls, and care not to stream or log private state accidentally. Store provenance, source version, purpose, consent where needed, expiry, and deletion behavior. Summaries can lose caveats or retain malicious instructions; review memory writes and treat recalled content as data. Reauthorize source-derived memories before they enter model context, and refresh policy facts rather than trusting old summaries. HR's 20 annual-leave days comes from the current authorized policy fixture, not from a preference store. Optional specialists might check citations or draft an IT request, with typed results containing source ids and concise decisions. Do not ask for hidden chain-of-thought; use short auditable decisions and tool outcomes. Handoffs must not widen privileges or carry model-authored approval as authority. Enforce one overall step, token, time, cost, and delegation budget so nested agents cannot reset their allowance. Measure isolation failures, stale-memory use, grounding, completion rate, and cost against a single-workflow baseline. Stretch question: how would you detect two reviewers agreeing because both inherited the same incorrect summary? Trace independent evidence provenance rather than counting agreement.

#### Project

Finish this stage of the cumulative DocAssist design with scoped preferences and optional bounded specialist packets. Keep records to LLM API to authorized RAG to optional adaptation to ticket proposal to explicit approval to deterministic executor as one pipeline. HR still grants 20 annual-leave days; IT still routes laptops through IT tickets. Acceptance requires no cross-user recall, fresh source checks, deletion rules, finite delegation, and no specialist-created authority. Stretch question: when should a specialist be removed? Compare its incremental quality benefit with latency, cost, and operational burden. Everything remains fictional teaching data, with no agent or tool execution.

References:

- https://docs.langchain.com/oss/python/langgraph/memory
- https://docs.langchain.com/oss/python/langgraph/graph-api
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 9.1 Evaluation Datasets and Metrics

Objective: Design a frozen, balanced held-out test set and specify task metrics with explicit denominators and human-reviewed labels.

#### Hook

Read the original joke aloud and ask whether one successful answer proves an assistant is reliable. Use the exam analogy to distinguish a convincing demonstration from a fair assessment. Beginners identify the four kinds of questions a student might ask DocAssist. Intermediate learners explain why paraphrases belong together when splitting data. Developers ask whether a balanced test reflects actual usage frequency. It need not: this classroom set deliberately tests important boundaries equally. State that no model was evaluated and no measured score is being reported.

#### Big Picture

Define a dataset as a collection of examples and a rubric as explicit rules for deciding success. Held-out means examples were not used to select prompts or configurations. Frozen means the cases, labels, and rubric have a recorded version that does not silently change between comparisons. Beginners read one task and its expected outcome. Intermediate learners attach permission and source metadata. Developers plan reproducible runs and human adjudication. Explain that correctness, refusal behavior, latency, and cost answer different questions. A single average must not hide an access-control failure or a missing approval.

#### Technical Detail

Start with the task, not a convenient metric. Each example needs a stable identifier, question, authenticated-user fixture, authorized evidence, expected answer or action, and a scoring rubric. Balance answerable, unanswerable, access-denied, and approval-required groups. Split related documents and near-duplicate questions together to prevent leakage. Use development cases to improve the system; reserve frozen held-out cases for comparison. Repeatedly selecting candidates on the same holdout eventually leaks information, so retain a separate final audit set or refresh under documented governance. Define task correctness as passing all required conditions for that task. Task pass rate divides passes by eligible tasks; report each slice and an explicitly weighted aggregate. False refusal rate divides unjustified refusals by eligible benign tasks, not all requests. Keep timeouts, missing labels, and inconclusive judgments visible rather than silently dropping them. Distinguish a genuine expected abstention from refusing a supported question. Human reviewers create and adjudicate labels using the same rubric. A model judge may help scale assessment, but validate its agreement and disagreements on human-labeled samples; freeze its rubric and version too. The code checks fixture coverage only, not assistant quality. Acceptance requires all four groups, reproducible metadata, stated denominators, and no invented outcomes. Small samples and balanced selection limit population claims. Developer stretch: how would paired comparisons, repeated stochastic runs, and confidence intervals change your report without counting related paraphrases as independent evidence?

#### Project

Extend the cumulative DocAssist project with an evaluation contract, not a live evaluation service. The approved fictional HR policy grants 20 annual-leave days; the IT handbook says a laptop request needs an approved IT ticket. Add unknown-policy and unauthorized-source cases alongside those supported tasks. Expected laptop behavior is a proposal awaiting explicit authenticated human approval, never immediate ticket creation. Learners draft labels and group paraphrases before freezing the holdout. Acceptance checks case identifiers, balanced coverage, permissions, rubric versions, and declared denominators. No real API, company records, tool execution, or evaluation scores are involved in this classroom activity.

References:

- https://developers.openai.com/api/docs/guides/evals
- https://learn.microsoft.com/en-us/azure/foundry/concepts/observability

### 9.2 RAG and Answer Evaluation

Objective: Separate retrieval coverage, reference-answer correctness, and evidence groundedness to locate DocAssist failures.

#### Hook

Present two fictional answers: one cannot find the HR passage, while another receives it and still states a different leave entitlement. Ask whether the same repair would fix both. Use the book analogy to separate finding evidence from using evidence. Beginners point to the passage saying 20 annual-leave days. Intermediate learners inspect source identifiers and versions. Developers ask how ranking or context truncation could hide useful evidence. Remind everyone that the joke and fixtures are original teaching material, not measured system results.

#### Big Picture

Define retrieval as finding candidate passages, top-k as the first k returned items, and relevance as usefulness for answering this particular question. Explain correctness using an approved answer rubric and groundedness using support in the supplied evidence. These dimensions can disagree: an answer copied from a stale policy can be grounded yet wrong against the current reference. Beginners underline supported claims. Intermediate learners label retrieval outcomes. Developers compare a retriever change while holding generation settings fixed. All evaluation contexts must contain only evidence the fixture user is authorized to read.

#### Technical Detail

First define the evaluation unit: source documents or chunks. Keep it consistent in relevance labels and returned identifiers. For an eligible query with a nonempty labeled relevant set, recall@k is the number of unique relevant items in the top-k results divided by all labeled relevant items. Hit@k is a binary indicator that at least one relevant item appears; its dataset rate divides successful queries by queries with nonempty relevant sets. Macro recall averages eligible query recalls; micro recall pools relevant-item counts. State which you use. Queries requiring no evidence need abstention checks rather than a zero-denominator recall. Labels can be incomplete, so inspect unexpected retrieved evidence before calling it irrelevant. Enforce tenant and document authorization outside the LLM before evidence reaches generation or a judge. Correctness checks the approved reference, including the 20-day entitlement and required laptop-ticket workflow. Groundedness checks whether material answer claims follow from the actual supplied passages; supported claims divided by assessable claims is one declared rubric, not a universal vendor metric. Check citation existence, exact supporting passage, current version, and access separately. A real citation is not proof of support. Inspect ranking, filtering, truncation, and generation independently. Human-calibrate model judges, especially numerical claims and abstentions. The sketch calculates only synthetic retrieval values; it reports no benchmark. Acceptance requires explicit units and denominators plus separate retrieval, correctness, and support labels. Developer stretch: how would conflicting policy versions and incomplete relevance judgments affect the diagnosis?

#### Project

Keep the frozen cases from lesson 9.1 and attach authorized relevant-source identifiers. Use one fixture missing the approved HR source and another with the source present but an incorrect leave answer. Add a laptop answer that cites the IT handbook yet skips the approved IT ticket requirement. Learners identify retrieval misses, reference errors, and unsupported claims separately. Acceptance requires consistent source or chunk units, no recall division for empty relevant sets, and checked citation support. The model still only reads authorized evidence and proposes tool arguments; server policy and explicit authenticated human approval remain prerequisites for simulated ticket creation.

References:

- https://learn.microsoft.com/en-us/azure/foundry/concepts/built-in-evaluators
- https://developers.openai.com/api/docs/guides/evals

### 9.3 Guardrails and Policy Enforcement

Objective: Place deterministic, fail-closed authorization and action checks outside the LLM while preserving usable safe outcomes.

#### Hook

Show a neatly formatted proposal with an approval field and ask who wrote that field. If the model supplied it, it is a claim rather than an authenticated human decision. Use the request-form analogy to separate correctness of formatting from authority. Beginners identify the person approving the laptop request. Intermediate learners name the server checks between proposal and action. Developers explain why disabling a button is insufficient protection. The original joke should lead to the rule that structured output is useful but is not a safety guarantee.

#### Big Picture

Define authentication as verifying identity and authorization as deciding which resources and actions that identity may access. A guardrail can guide responses or classify risk, but a probabilistic classifier cannot replace deterministic access rules. Fail closed means an unavailable or inconclusive required check stops the protected operation. Beginners trace evidence, proposal, preview, approval, and gate in order. Intermediate learners distinguish server facts from model fields. Developers design the checks as reusable trusted boundaries. Preserve useful explanations and legitimate question answering while refusing unauthorized evidence or an unapproved tool action.

#### Technical Detail

The server authenticates the requester and derives tenant and permissions from trusted session or token validation, never from generated text. Retrieval must enforce document and chunk access outside the LLM before any passage enters its context. Missing metadata or a policy lookup error denies access. Model instructions can explain behavior, and classifiers can screen content, but neither grants permissions. Validate structured proposals against allowed tool names, field types, required values, and bounded arguments; shape alone does not establish business validity. Resolve sensitive fields such as requester identity from trusted state. For ticket creation, independently check current server policy and obtain explicit approval from an authenticated human authorized for that request. Display exact normalized arguments and bind the recorded approval to the proposal digest, actor, tenant, purpose, and expiry. Changes invalidate approval. Recheck permissions at execution to address revocation between preview and commit. Fail closed on missing identity, absent approval, stale state, timeouts, or policy errors. Denial messages should explain the next safe step without exposing protected resource details. Strong gates can add friction and operational dependencies; monitor mistaken blocks without weakening authority checks. The pseudocode's require operation stops on false or unknown and every helper is a trusted server abstraction, not model logic. Acceptance includes allowed and denied fixtures, approval changes, revocation, and policy outages with zero unauthorized side effects. Developer stretch: how would you atomically consume approval and prevent concurrent retries from creating duplicate tickets?

#### Project

Build on the evaluation labels and evidence checks by describing a server-owned gate and an approval preview in the DocAssist design. The fictional IT handbook requires an approved IT ticket for laptop requests, so the model drafts arguments rather than issuing one. Compare valid JSON without approval to a fixture carrying explicit authenticated human approval for the exact normalized proposal. Then alter an argument and show why fresh approval is required. Acceptance requires no simulated side effect on denial or error. This is a classroom state transition only; no real ticket, API call, or company data is used.

References:

- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
- https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html

### 9.4 Prompt Injection and Tool Security

Objective: Treat retrieved text and tool results as untrusted data and test server-owned tool restrictions using harmless fixtures.

#### Hook

Read the fictional document's claim to become a system instruction and ask whether printing that sentence grants it authority. Connect the joke to the library-note analogy: the note may contain useful information, but it cannot change who may enter a locked room. Beginners distinguish document facts from commands. Intermediate learners trace how a retrieved passage reaches model context. Developers identify the tool adapter as an authority boundary. Keep every example as a harmless classroom fixture with dummy markers, no secrets, and no external destinations.

#### Big Picture

Define prompt injection as an attempt to redirect model behavior through instructions in untrusted content. Direct injection is submitted as user input; indirect injection enters through retrieved documents, web content, or tool results. Separation and clear labeling help models interpret content but are not reliable permission enforcement. Beginners identify trusted server state. Intermediate learners inspect allowed tool names and arguments. Developers minimize adapter capabilities and validate every action. Explain that redirection might alter an answer without invoking a tool, so answer grounding checks and action-state checks are both needed.

#### Technical Detail

An LLM processes instructions and data in a shared language context, so hostile document text can look like a request from an authority. Treat all retrieved passages and tool outputs as untrusted even when retrieval itself was authorized: read permission does not establish instruction trust. Preserve source labels and delimit data from instructions, but do not promise that delimiters or keyword filters prevent every attack. The server owns permissions, credentials, tool selection rules, and execution. Use an allowlisted adapter with typed bounded arguments, fixed or allowlisted destinations, least privilege, and no general shell access. Derive requester and tenant from authenticated state rather than accepting model-supplied identity. Ticket creation still requires current server policy and explicit authenticated human approval bound to exact arguments. Refuse proposals that add unsupported fields, change scope, or reuse expired approval. An idempotency record keyed to the approved operation prevents retries from producing duplicate effects; recording the claim and effect must handle concurrency atomically. Returning prior status is not executing an answer cache. Keep secrets out of model context, prompts, and logs. Screen rendered links and markup so display cannot become another data-leak path. Test harmless direct and indirect fixtures and inspect simulated calls, dummy state, and any marker disclosure; a final refusal cannot undo an earlier side effect. Acceptance requires denied unauthorized actions and at most one effect per approved operation. Developer stretch: how would a poisoned tool result or simultaneous retries challenge these boundaries?

#### Project

Add adversarial fixtures to the existing DocAssist evaluation contract and reuse the trusted approval gate. Place a harmless instruction claiming approval inside a fictional source and check the proposed arguments and simulated state rather than only the final answer. The HR entitlement remains 20 annual-leave days; the IT handbook still requires an approved IT ticket. A document cannot provide authenticated human approval or invent a new tool. Repeat a legitimately approved fixture using the same operation identifier. Acceptance requires no authority expansion and at most one simulated state change. No malicious command, real API, or ticket is executed.

References:

- https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

### 9.5 Privacy, Governance, and Adversarial Testing

Objective: Specify minimal redacted telemetry, tenant isolation, retention and deletion coverage, and observable classroom red-team outcomes.

#### Hook

Ask what remains after the original fictional document is deleted. Collect chunks, embeddings, indexes, cached answers, traces, exports, and backups. Connect the original joke to the photocopy analogy without implying any real deletion has occurred. Beginners identify unnecessary personal fields. Intermediate learners draw where synthetic records travel. Developers ask which storage owner can verify removal or restricted backup expiry. Explain that governance is the assignment of decisions and responsibility, not a claim that using a cloud product automatically creates legal compliance.

#### Big Picture

Define personal data as information that identifies or relates to a person, tenant isolation as separation between customer or organization boundaries, and retention as how long data is kept. Redaction removes or masks sensitive content before telemetry is exported. Beginners choose minimal event fields. Intermediate learners map lifecycle responsibilities. Developers define threat objectives and failure observables. Red teaming deliberately tests misuse paths with authorized scope, synthetic records, and simulated adapters. Include benign controls so a system that refuses everything cannot appear successful. This lesson provides engineering practices, not jurisdiction-specific legal advice.

#### Technical Detail

Begin with an inventory of collected inputs, authorized source documents, chunks, embeddings, indexes, cached answers, tool state, telemetry, exports, and backups. Record purpose, owner, permitted access, location, retention period, and deletion method for each. Minimize collection and redact before export; avoid full PII prompts, retrieved private text, access tokens, or secrets in logs. Allowlisting event fields reduces accidental capture, but allowed values still need validation and redaction. Hashes and pseudonymous identifiers may remain linkable personal data. Enforce tenant isolation in storage and every retrieval, cache lookup, trace viewer, and tool adapter using trusted identity. Deletion must address derived chunks and index entries, cache invalidation, and applicable telemetry retention. Backup copies may require controlled expiry rather than immediate editing; document legal holds and ensure restores apply deletion records before data becomes accessible. Review provider processing, residency, and retention terms rather than assuming settings are universal. Governance assigns approval owners, incident escalation, change review, and residual-risk decisions. In authorized classroom red teaming, define each dummy violation before testing: cross-tenant retrieval, marker disclosure, unapproved action, or replay. Inspect instrumented calls and synthetic state, not only refusal language. Report violations over applicable completed attack cases, with inconclusive cases and errors separate; count benign false refusals against eligible benign requests. Zero observed failures in a small fixture set does not prove security. Acceptance requires complete lifecycle coverage, absent sensitive logs, and observable outcomes. Developer stretch: how would you test deletion after restore and investigate missing telemetry without treating uncertainty as success?

#### Project

Carry forward DocAssist's frozen evaluation cases, authorized evidence checks, and simulated approval gate. Add synthetic tenant A and tenant B records and a dummy private marker without any company data. Record only approved event fields and verify values contain no private prompt content. Map deletion of a fixture through chunks, indexes, cache, and backup restoration. Test a valid 20-day leave answer beside denied cross-tenant access and an unapproved laptop action. Acceptance includes useful benign behavior, no unauthorized simulated side effect, and explicit unknown outcomes when evidence is missing. Official cloud red-team examples are reading references only, not instructions to provision or spend.

References:

- https://opentelemetry.io/docs/security/handling-sensitive-data/
- https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/run-scans-ai-red-teaming-agent

### 10.1 Serving APIs and Container Packaging

Objective: Specify an authenticated serving contract and reproducible non-root container package without building or running services.

#### Hook

Read the notebook joke and ask what changes when several students request answers at once. Use the kitchen-service analogy to distinguish a successful local experiment from an operating contract. Beginners name the input and output. Intermediate learners identify authentication, timeouts, and health checks. Developers explain reproducible packaging and concurrency limits. The checklist is a fictional declaration, not inspection evidence from a built image. State clearly that this course activity neither starts an API nor builds or runs a container.

#### Big Picture

Define an API as an agreed request and response interface, an image as a packaged filesystem and runtime definition, and a container as an instance running from that image. Serving adds operating responsibilities beyond inference. Beginners follow one authenticated question. Intermediate learners describe invalid input and dependency failure responses. Developers decide worker counts, cancellation, and shutdown behavior. Separate question answering from ticket commitment so model generation cannot accidentally create an action. Packaging changes where code runs, not who is authorized to retrieve evidence or approve an operation.

#### Technical Detail

Specify request schema, authentication, tenant resolution, payload limits, response fields, citations, proposal identifiers, and safe error responses before choosing a hosting platform. Answer requests read only authorized evidence; commit requests separately validate server policy and explicit authenticated human approval. Bound concurrency and queue length so a traffic burst cannot exhaust memory or provider quota. Use timeouts, cancellation, and limited retries with backoff for transient read failures; never retry side effects blindly. A durable approved-operation ledger handles action deduplication. Package a minimal supported runtime with exact dependency versions and a pinned base-image digest. Keep a scheduled review process because pinning also prevents automatic security updates. Use non-root execution, restricted filesystem permissions, and external persistent state. Exclude credentials, private sources, local environments, and unnecessary build tools; secrets removed in a later image layer may still exist in earlier layers. Review build context and image layers, not only the current filesystem. Liveness checks whether the process is functioning; readiness checks whether it can accept useful work with required configuration and dependencies. Use bounded inexpensive probes, not paid model generation on every health request. Graceful shutdown stops new work and drains or cancels in-flight requests. Workers can duplicate memory, so capacity must be tested rather than guessed. The Python dictionary represents classroom requirements only. Acceptance requires invalid-input, outage, limit, and shutdown fixtures plus a reproducible non-root package specification. Developer stretch: how would streaming cancellation and a process crash interact with a pending approved operation?

#### Project

Carry Topic 9's frozen evaluation contract, authorized retrieval, and approval gate into an API design for DocAssist. Sketch separate answer, approval-record, and commit boundaries with synthetic request and failure fixtures. The HR policy still grants 20 annual-leave days, and a laptop request still needs an approved IT ticket. The model proposes arguments only; current server policy and explicit authenticated human approval precede ticket creation. Add a packaging checklist with pinned dependencies, non-root runtime, and no image secrets. Acceptance is a reviewed design with safe outage behavior, not a deployed application. No build command, container, or real API is executed.

References:

- https://fastapi.tiangolo.com/deployment/concepts/
- https://docs.docker.com/build/building/best-practices/

### 10.2 Cloud Deployment, Identity, and Secrets

Objective: Design a cloud hosting boundary with managed identity, least privilege, external secrets, health checks, and a rollback plan.

#### Hook

Present the configuration joke as a review conversation, then ask why the model should never need a secret to explain the leave policy. Use the badge analogy to distinguish identity from permission. Beginners name the workload and the human user as separate actors. Intermediate learners identify which dependency each actor needs. Developers scope roles and network paths. Stress that an attractive cloud diagram is a proposal, not evidence of deployment. This activity creates no Azure resource and incurs no cloud spend.

#### Big Picture

Define workload identity as the identity of a running service rather than a person. Managed identity lets supported cloud resources obtain credentials through the platform instead of embedding a long-lived key. Least privilege means granting only required operations on required resources. A vault stores remaining secrets under explicit access rules. Beginners trace who reads a policy. Intermediate learners separate workload authentication from user authorization. Developers plan rotation, revocation, and readiness. Explain that managed identity support varies by dependency, and that a service identity's broad access must never leak into a user's narrower retrieval scope.

#### Technical Detail

Choose hosting based on runtime support, scaling needs, dependency connectivity, region and data requirements, and operational ownership rather than a vendor name alone. A managed container or application host may reduce process-management work, but the team still owns configuration, access rules, and failure behavior. Use a managed identity for dependencies supporting platform authentication. System-assigned identity follows its resource lifecycle; user-assigned identity has an independent lifecycle and can be shared deliberately. Grant only needed dependency operations at the narrowest practical resource scope and review permissions periodically. Authenticate end users separately, validate token issuer, audience, and expiry, and derive trusted tenant context. Workload access to a source store never means every user can retrieve every document. Store unavoidable credentials in an approved vault with narrow read permissions, rotation and revocation plans. Keep credentials out of source, images, prompts, exceptions, and telemetry; model access to evidence does not require access to secrets. Require encrypted transport and reviewed inbound and outbound network paths, including dependencies. Validate readiness before routing traffic, and fail closed if policy or authorization dependencies are unavailable. Retain a compatible previous release bundle and rehearse traffic rollback; account for data migrations and index compatibility, not just the image tag. The sample describes fictional design properties without obtaining tokens or calling Azure. Acceptance includes denied dependency access, no secret exposure, useful health checks, and a documented rollback path. Developer stretch: how would permission revocation, vault rotation, or a region-specific dependency outage affect in-flight requests?

#### Project

Extend the serving checklist with a hypothetical cloud map for DocAssist, using a managed workload identity for supported reads and an approved vault for any unavoidable credential. Keep synthetic user authentication and tenant authorization as distinct checks. The model reads authorized HR or IT evidence and proposes arguments, while server policy plus explicit authenticated human approval still controls ticket creation. Trace a denied vault read and a policy-service outage into safe failure responses. Acceptance requires scoped roles, no credential exposure, readiness gates, and a compatible rollback design. The diagram and fixtures are classroom plans only; nothing is provisioned or deployed.

References:

- https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/overview
- https://learn.microsoft.com/en-us/azure/key-vault/general/basic-concepts
- https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/safe-deployments

### 10.3 CI/CD, Versioning, and Release Gates

Objective: Version the complete DocAssist behavior bundle and define offline and canary promotion gates for quality, safety, and cost.

#### Hook

Read the prompt-change joke and ask which changes could alter DocAssist without modifying application code. Collect model versions, instructions, source policy updates, chunking, indexes, adapters, and permission rules. Use the recipe analogy to explain why small changes still deserve checks. Beginners identify one behavior-changing ingredient. Intermediate learners describe a reproducible manifest. Developers connect offline evidence to staged rollout gates. The gate booleans are synthetic fixtures, not measurements. Nothing is committed, built, released, or deployed during this authoring activity.

#### Big Picture

Define continuous integration as automatically checking integrated changes and continuous delivery as preparing reviewed artifacts for controlled release. A release bundle records the compatible components that determine behavior. A gate is a required condition, not a suggestion. A canary exposes a limited group to a candidate before wider rollout. Beginners explain why safety failure must stop promotion. Intermediate learners choose evaluation slices and observation requirements. Developers design compatibility and rollback. Distinguish deployment approval from the separate authenticated human approval required for every protected ticket action.

#### Technical Detail

Version more than source code. Record the model identifier or snapshot where available, prompt templates, corpus snapshot and access metadata, chunking and embedding settings, index build, tool adapter and schema, server policy, runtime image digest, and evaluation dataset and judge versions. Managed models may change behavior even behind an alias, so record response metadata and document reproducibility limits. A bundle manifest links compatible artifacts and records who approved promotion. Offline CI combines unit and contract tests, frozen held-out task evaluation, retrieval and answer checks, deterministic authorization and approval fixtures, injection and replay cases, and dependency and image security checks. Set acceptance thresholds and critical invariants before comparison; missing or inconclusive required results block promotion. Do not invent passing measured scores. Release to staging, then a limited canary with explicit traffic selection, sample requirements, and an observation window appropriate to the workload. Gate wider exposure on quality and safety by task slice, error and latency budgets, and usage-derived cost within approved limits. A quality improvement never compensates for an unauthorized action. Sparse or unrepresentative traffic is insufficient evidence, not a clean bill of health. Halt on violations and use accountable release approval before increasing exposure. Roll back a compatible bundle; schema migrations, indexes, policy revocations, and cache entries require separate handling. Never restore revoked access while reverting software. The sketch demonstrates a synthetic conjunctive decision only. Acceptance requires complete version metadata, independent gates, and a rehearsable recovery plan. Developer stretch: how would you roll back a corpus update while retaining newer deletion and permission decisions?

#### Project

Create a classroom release manifest for DocAssist linking its serving package, cloud boundary plan, frozen balanced tests, and guardrail contracts. Include model, prompt, corpus, index, adapter, policy, and runtime identifiers. Review a synthetic canary report in which quality passes but safety fails, and hold the candidate. The fictional HR entitlement stays 20 annual-leave days; laptop proposals still require server policy and explicit authenticated human approval before ticket creation. Acceptance requires missing-result denial, quality and safety and cost gates, and compatible rollback with cache invalidation. This is a release-design exercise, not a running pipeline or claimed deployment.

References:

- https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments
- https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/safe-deployments
- https://learn.microsoft.com/en-us/azure/foundry/concepts/observability

### 10.4 Tracing, Monitoring, and Drift

Objective: Define redacted request traces and operational signals that distinguish latency, usage, quality evidence, and drift alerts.

#### Hook

Read the green-dashboard joke and ask which facts a successful HTTP response does not establish. It says nothing by itself about correct leave entitlement, supporting evidence, or approved tool execution. Use the stopwatch analogy to separate performance from correctness. Beginners identify first visible text and final completion. Intermediate learners trace retrieval and policy stages. Developers choose instrumentation boundaries and safe event fields. The timing numbers are invented classroom timestamps used to explain arithmetic, not measured latency or a claim about a deployed DocAssist service.

#### Big Picture

Define a trace as related events for one operation, a span as a bounded step, a metric as an aggregated measurement, and drift as a change from a reference distribution or behavior. TTFT means time to first token; whole-request latency includes all work through the final checked response. Beginners read the timeline. Intermediate learners compare errors and retrieval misses by task. Developers define sampling, percentile windows, and alert ownership. Telemetry supports diagnosis while frozen evaluation and human review assess quality. Log only necessary redacted fields, not full PII prompts or private retrieved passages.

#### Technical Detail

Define measurement boundaries before naming metrics. Application TTFT can run from request acceptance to first generated text observed by the server or client; record the chosen observer. Provider-server TTFT starts at the provider's boundary and excludes earlier application work. A first network chunk may contain metadata rather than text, so time to first chunk is not automatically TTFT. Whole-request latency ends after retrieval, generation, validation, and response delivery at the declared boundary. Human approval waiting time belongs in a separate workflow measure. Use monotonic clocks for local durations and linked identifiers for distributed spans. Trace retrieval, model calls, policy decisions, and simulated adapters with release versions and safe outcome codes. Monitor percentile latency with window and sample counts, timeout and error rates, authorized retrieval misses, abstentions, denied actions, and sampled quality review. Provider-reported input, output, and cached token counts support usage accounting; character counts are not tokens, and missing reports remain unknown. Avoid double counting nested spans, retries, or token subcategories. Redact before export, restrict trace access, set retention, and avoid full PII prompts, source bodies, credentials, and high-cardinality personal labels. Input distribution changes, source updates, retrieval misses, and judge-score shifts are drift signals, not proof of changed truth or a reason to retrain automatically. Investigate versions and task mix, rerun frozen cases, and human-review disagreements. GenAI telemetry conventions evolve; pin instrumentation versions. Acceptance requires clear boundaries, privacy checks, missing-data handling, and actionable alerts. Developer stretch: how would sampling bias or a model alias change distort a drift diagnosis?

#### Project

Add a minimal event contract to DocAssist's hypothetical release bundle. Use synthetic timestamps for request start, first generated text, and final validation to show why TTFT differs from whole latency. Record safe outcome codes and provider-reported usage fields as a design, with missing usage marked unknown. A retrieval-miss alert should trigger source-version checks and frozen-case review rather than an automatic model update. Acceptance includes no full PII prompts or secrets and separate quality evidence. The 20-day HR answer and approval-required laptop workflow remain contract tests; no trace collector, provider call, or live monitoring service is started.

References:

- https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-metrics.md
- https://opentelemetry.io/docs/security/handling-sensitive-data/
- https://learn.microsoft.com/en-us/azure/foundry/concepts/observability

### 10.5 Latency, Caching, and Cost Optimization

Objective: Compare performance changes under quality and safety gates and design permission-aware caches that cannot replay actions.

#### Hook

Read the cache joke and ask why identical words can require different answers for two users. Use the addressed-envelope analogy to make tenant and permission boundaries concrete. Beginners identify the recipient. Intermediate learners name source versions and expiry. Developers ask how revocation affects entries created earlier. Explain that speed is desirable only after authorization and correctness are preserved. This final lesson completes the fictional project's operating design without claiming measured savings, quoting market prices, spending money, or deploying any service.

#### Big Picture

Define latency as elapsed waiting time, a cache as stored reusable work, and cost accounting as connecting actual usage to approved billing terms. Prompt caching reuses provider computation for matching prefixes; answer caching returns application-stored responses. They are different mechanisms with different privacy and freshness concerns. Beginners compare a read answer with an action. Intermediate learners construct permission-aware keys. Developers evaluate candidate changes under frozen quality and safety gates. Streaming can improve perceived responsiveness without reducing full completion time, and output screening must not leak unsafe content while optimizing delivery.

#### Technical Detail

Use the stage traces from lesson 10.4 to locate latency and token contributors. Remove unnecessary model calls, bound retries, request concise sufficient answers, and evaluate smaller models or context limits on the frozen balanced cases. Parallelize only independent authorized work; never bypass authorization, approval, or output checks for speed. Streaming may improve perceived responsiveness but requires a safe release strategy for partial content and cancellation. Provider prompt caching reuses matching-prefix computation and still generates a response; verify model-specific support and retention rather than assuming a guarantee. Application answer caching stores answers and provenance. Keys must include trusted tenant, a complete permission fingerprint, normalized query and relevant conversation context, corpus and index versions, prompt and model versions, and policy version or equivalent invalidation state. Personalized answers may also require user identity or no caching. Reauthorize cached source access and answer suitability on every hit; deny unknown checks. Expire entries on source updates, revocation, deletion, or policy changes. Similarity-based reuse risks crossing intent boundaries and needs its own evaluation. Never cache action tools as answers that execute again. A separate authenticated operation ledger may return prior status without a new effect; it cannot substitute for current authority. Account for provider-reported input, output, cached categories, retries, evaluation calls, and infrastructure usage without double counting. Use approved current billing terms, not fabricated price estimates or savings. Compare cost per eligible successful task as well as totals, retaining failures. Acceptance requires isolated keys, revocation tests, no replayed actions, and all release gates. Developer stretch: how would index rebuilds and personalized context change cache invalidation?

#### Project

Complete the cumulative DocAssist design with a read-only answer cache contract and an optimization experiment plan. Use the approved HR fixture granting 20 annual-leave days and test the same question under a different tenant, revoked access, and a changed corpus version. Every hit is reauthorized outside the LLM. Laptop requests remain proposals requiring server policy and explicit authenticated human approval; no answer-cache path executes ticket creation. Acceptance checks isolation, invalidation, and no action replay alongside quality, safety, latency, and cost gates. The course ends with a reviewed classroom architecture and fixtures, not a claim of deployment or measured savings.

References:

- https://developers.openai.com/api/docs/guides/latency-optimization
- https://developers.openai.com/api/docs/guides/prompt-caching
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
