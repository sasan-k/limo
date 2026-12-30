# Software Factory — Architecture

Diagrams of what this repo builds. Decisions and rules live in [DESIGN.md](DESIGN.md); this file only draws them.
Keep it in sync whenever stages, artifacts, scripts, or install layout change.

## 1. Pipeline and escalation

```mermaid
flowchart LR
    H([Human: Plan page intake<br/>RQ-n request.md]) -->|Create tickets button| S1
    S0[0 · Architecture<br/>high model · manual] -->|context/ snapshot| S1
    S1[1 · Spec<br/>high model · manual] -->|RQ-n/map.yaml DAG<br/>scenarios, nfr.md| S2
    S1 -->|open questions: pause| IN[[Inbox]]
    IN -->|answers: resume| S1
    S2[2 · Plan<br/>high model · Plan on the Board:<br/>one run for the planning column] -->|plans/TKT-n.md, local<br/>builds on its own once deps done<br/>and a run slot is free| S3
    S3[3 · Build<br/>model per ticket: plan's complexity<br/>low Haiku 5.5 · medium Sonnet 5 · high Opus 4.8<br/>human or resolver can change it on the ticket<br/>code + doc updates] -->|LIMO_VERIFY_STAGE off| QA[QA · LIMO_QA_STAGE<br/>uses the change: real calls, a browser on video<br/>proof stays in Limo]
    QA -->|failed: findings, args qa=k| S3
    QA -->|failed twice in a row: blocked| R
    QA -->|passed, or could not be tried| DOCS[Docs · Settings switch, on by default<br/>user guide only, when the change affects it]
    DOCS -->|first MR of the ticket| APPROVE([You: proof + docs summary<br/>in the Inbox])
    APPROVE -->|Run QA again| QA
    APPROVE -->|send back with a note| S3
    APPROVE -->|approve: MR opens| MRV
    DOCS -->|MR already open:<br/>pushed, nobody asked| MRV{{In review<br/>MR checked on a timer<br/>or Check MR}}
    S3 -->|LIMO_VERIFY_STAGE off: a context/ file the<br/>plan's Doc updates name left untouched<br/>on the branch → verified| CL[Close<br/>applies them, code wins → review]
    CL --> QA
    MRV -->|conflicts with main: fix pass, same MR;<br/>reviewers asked at every push| S3
    MRV -->|review comments · failed pipeline<br/>LIMO_TRIAGE_FEEDBACK on:<br/>trigger feedback, ticket held| TRI{{Triage, cheapest first<br/>1 rules: infra failure → jobs again ·<br/>stalled pass → model one tier up<br/>2 judge: Sonnet, no tools, one answer<br/>bundle = feedback, Design, diff, build runs<br/>3 resolver (Opus) only when judge unsure}}
    TRI -->|code needed: retry build + note<br/>(+ model up/down) · no decision:<br/>the fix pass as it came| S3
    TRI -->|no code needed: reply on the MR,<br/>reviewers asked again ·<br/>not the change's fault: failed jobs again| MRV
    TRI -->|resolver not confident| H2
    S3 -.->|fix pass left ❓ items:<br/>trigger questions → resolver<br/>(bundle: host's MR view, every failure)<br/>fix with the answer · dismiss · or you| R
    TRI -.->|decided by rule · triage · resolver ·<br/>held or came back| AUD
    MRV -->|merged| DONE([done])
    S3 -.->|red pipeline, fix pass changed nothing:<br/>failed jobs run again once;<br/>green → back to review| MRV
    DONE -.->|a fix pass the merge overtook:<br/>its changes → follow-up MR<br/>limo/TKT-n-followup-N; ticket stays done| MRV
    S1 -.->|summary.md: what changes,<br/>in plain words · tickets/TKT-n.md:<br/>each ticket's brief with examples| H
    H -->|Revise tickets: feedback while<br/>every ticket is todo, none queued<br/>feedback.md · old files → history/rev-n| S1
    DONE -->|every ticket of RQ-n done:<br/>runner starts it on its own| G[Guide<br/>Haiku · writes only check.md]
    G -->|How to check it in production:<br/>checklist on the Plan page| H
    H -.->|Tokens page: Analyze| AU[Auditor<br/>Sonnet · reads the token audit,<br/>run turns, agent prompts<br/>writes only report.md]
    AU -.->|causes and fixes| H
    S3 -->|LIMO_VERIFY_STAGE on| S4
    S4{4 · Verify<br/>high model}
    S4 -->|pass: verified| S5[5 · Close<br/>light model]
    S4 -->|build failure<br/>build_tries < 2| S3
    S4 -->|plan failure, or build failure<br/>after 2 tries: sent back<br/>to the resolver| R
    H2 -->|Re-plan / Retry build /<br/>Accept as is| S2
    S4 -->|spec failure<br/>blocked| R
    S4 -->|blocked, resolver tried 3×<br/>since last plan revision / reply:<br/>inbox with report digest| H2
    R{{Resolver<br/>high model<br/>investigates itself: git · fx read · Limo DB · MR on host<br/>its decision holds until its run starts}}
    ASK([Ask the resolver<br/>ticket details, any time]) -->|human-request:<br/>open incidents close| R
    R -->|fix: note → fix pass<br/>on the open MR ·<br/>retry build + note:<br/>one extra change, then the plan<br/>note = change + why · evidence · human asked<br/>either may set the build model (over a human's pick)| S3
    R -->|high confidence, no approval:<br/>retry / rebuild fresh / answer Q /<br/>edit ticket / re-plan (built too)<br/>re-plan note = fix + why · evidence ·<br/>human asked · reports| S2
    R -->|only a strong case:<br/>spec decision, human-only access,<br/>no evidence, loop guard| H2
    R -.->|every incident: why, sent by,<br/>diagnosis, action, result, moves| AUD[(Resolver audit<br/>page + ticket details)]
    AUD -.->|with moves, runs, review feedback:<br/>Summarize button| SUM[[Ticket summary<br/>Haiku · no tools · a few bullets]]
    R -.->|gitlab-query| GL[(GitLab<br/>issue with full spec + MR per ticket)]
    TS([Audit step: Run audit<br/>due at 3+ builds, 3+ resolver runs<br/>or budget spent · also Troubleshoot ⋯]) -->|records + host's MR view<br/>+ token audit| TR[Troubleshooter<br/>Opus · read-only: view of work, project,<br/>ticket, Limo source, transcripts · git · db_query]
    TR -.->|For you: plain account<br/>For an agent: cause, evidence,<br/>fix ticket, improve Limo| DG[(work/troubleshoot/TKT-n/diagnosis.md)]
    R -->|not confident:<br/>Inbox escalation| H2([Human])
    H2 -.->|escalation card: full stop report,<br/>failed commands, resolver attempts| AUD
    H2 -.->|Continue / Retry stage<br/>in the Inbox| R
    S3 -.->|step not doable: stop| S4
    S5 -->|doc updates, ADR status,<br/>ticket done| S0
    Q[(questions.md)] -.->|ambiguity: never guess| H2
    S1 -.-> Q
    S2 -.-> Q
```

## 2. Artifacts: who writes, who reads

```mermaid
flowchart TB
    subgraph CTX["context/ — snapshot: what agents follow"]
        IDX[INDEX.md · stack · layout · api · data<br/>code-rules · security · performance · testing<br/>glossary · questions]
    end
    ADR[(context/adr/ADR-n.md<br/>why, for humans<br/>only Build reads)]
    subgraph WORK["work/"]
        RQD[requirements/RQ-n/request.md<br/>+ images/ pasted pictures<br/>from intake]
        REQ[RQ-n/ reqs.md · scenarios/*.feature<br/>nfr.md · questions.md]
        MAP[RQ-n/map.yaml<br/>ticket definitions + DAG]
        PLAN[plans/TKT-n.md<br/>design · quality · op matrix · FTs<br/>context pack · steps · doc updates]
        REP[reports/TKT-n-build/verify/close]
    end
    CODE[(Target code + tests)]

    Arch[Architecture] -->|writes, commits + pushes to limo/architecture-n<br/>MR into the default branch| CTX
    Arch -->|writes accepted ADR records| ADR
    Spec[Spec] -->|prompt: request.md,<br/>INDEX.md, glossary| RQD
    Spec -->|writes| REQ & MAP
    Spec -->|writes glossary| IDX
    RQD & REQ & MAP -.->|pushed to limo/RQ-n after each step<br/>MR · its tickets wait for the merge| RQMR[(RQ-n MR)]
    PLAN & REP -.->|ship in the ticket's MR| TMR[(TKT-n MR)]
    Plan[Plan] -->|reads on demand| CTX
    Plan -->|writes| PLAN
    Plan -->|writes proposed ADR record<br/>+ rule as doc update| ADR
    Build[Build] -->|led by the plan, starts from the context pack;<br/>full control: changes anything it is<br/>highly confident is correct,<br/>lists it under Deviations| PLAN
    Build -->|writes| CODE & REP
    Build -->|long build: one fresh session per window of steps,<br/>hand-over via build-progress file| REP
    Verify[Verify] -->|runs tests, reviews diff| CODE
    Verify -->|writes| REP
    Close[Close] -->|applies doc updates,<br/>code wins| CTX
    Close -->|accept / reject| ADR
```

## 3. Traceability chain

```mermaid
flowchart LR
    RQ[RQ-n<br/>request.md] --> REQ[REQ-n<br/>reqs.md] --> SC[SC-n<br/>.feature tag] --> TKT[TKT-n<br/>map.yaml] --> OP[OP-n<br/>plan operation] --> FT[FT-ticket.k<br/>plan + test name] --> STEP[STEP-n<br/>plan]
    NFR[NFR-n<br/>nfr.md] -->|Plan| ADRn[ADR-n]
    SC -.->|covered by| FT
    OP -.->|op × category cell| FT
```
`fx trace-check` fails on any uncovered scenario, empty matrix cell, or FT missing from code.

## 4. Ticket lifecycle

```mermaid
stateDiagram-v2
    [*] --> todo
    todo --> planned: Plan (plan_tries +1 on revision)
    planned --> built: Build (build_tries +1)
    built --> verified: Verify pass
    built --> planned: Verify, build retry
    built --> todo: Verify, re-plan (build_tries=0)
    built --> blocked: Verify, limits hit / spec issue
    verified --> review: Close (MR/PR open)
    review --> done: MR/PR merged
    review --> planned: changes requested, fix pass
    review --> review: status reply (no fix) · past the review round limit (resolver: reply, rerun CI, or Inbox)
    review --> planned: past the round limit, resolver sure code is left (once in a row)
    review --> review: 2 checks with nothing new → resolver (stalled): ask to approve · reply · rerun CI · wait; 3 tries, then you
    review --> todo: changes requested, re-plan
    todo --> abandoned: Close abandon
    planned --> abandoned: Close abandon
    planned --> awaiting_approval: Manual mode, stage result held
    built --> awaiting_approval: Manual mode
    verified --> awaiting_approval: Manual mode
    review --> awaiting_approval: Manual mode
    awaiting_approval --> planned: approve (stage result) or reject (rerun stage with note)
    awaiting_approval --> blocked: reject at attempt limit (limits incident)
    blocked --> [*]: human
    done --> [*]
    abandoned --> [*]
```
Archive works on a whole requirement in any of these states: its tickets keep their status but leave the board, the runner, MR checks, issue sync and the inbox (`fx` hides them; `FX_ARCHIVED=all|only` shows them) until Restore.

## 5. Runtime: standalone app (target design)

```mermaid
flowchart LR
    subgraph APP["factory repo = the app (clone and run)"]
        AG[agents/&lt;name&gt;/prompt.md<br/>+ refs/ templates]
        UI[ui/ — style guide context/ui.md · Radix Colors<br/>home dashboard (banner: every repo with its default branch) · sidebar shell + this month's cost + engine commit (Restart engine when stale) · project picker · runner switch<br/>agent cards in agent hues: working now · model picker · runs list (agent, ticket, result, cost) · one ticket board + ticket details (overview: health line + cost/tokens/review rounds/tries/age tiles · one action bar · steps in time order, each with its time and a short line: ticketed · runs · MR opened/updated · feedback (review, build failed, approved) · merged · closed · spec/scenarios/plan loaded on open · brief in plain words · build model at the top (plan's pick · set by you · picked by resolver + why) · Triage step (pink) · per run: Context report · run under way: What is it doing?) · drag to queue for planning<br/>Plan: intake · Import issue (#N or URL) · RQ list (Archived toggle) · Create tickets · Feedback on the tickets (thread + Revise tickets) · spec log · RQ branch: Create MR / Push again · its tickets · Archive (opt. close issues/MRs) / Restore<br/>Architecture: 3 run buttons · context/ docs (open branch, else default) · git history · run log · Create MR / Push again · Review feedback + Apply feedback · Needs you (Done)<br/>prompt editor<br/>inbox: escalations (real errors · Retry stage) · budgets · spec questions · approvals (approve / reject with note) · review to-dos (Done)<br/>top bar: working badge (glows info blue while an agent runs → Agents) · runner switch + Approval mode (Auto / Manual)<br/>cost: per requirement · filters · a ticket's cost = its runs + token audits of it + batch plan share + Summarize calls<br/>tokens: audit of a ticket or RQ · Analyze (auditor) · report<br/>settings: projects · add project / add repo with Test first · per repo: test connection · sync · default branch · commit author · reviewers · MR labels · remove · agent models · context audit · budgets · engine (read-only)<br/>Architecture: repo picker (each repo its own context/) · board: repo chip · part of TKT-n<br/>pipelines: per-ticket stage strip · node drawer]
        subgraph ENG["engine/ (Python)"]
            RUN[Runner<br/>ships ticket MRs code only (plans + reports stay local)<br/>ship: commit · merge origin's ticket branch + main · push (a conflict → Build) · MR title type(scope): title · rewrite MR description (Problem · Solution · Closes #N) · new MR: assignee = signed-in user + repo labels · ask reviewers<br/>poll: conflicts (merge-tree) + red CI → fix pass · commits a stopped fix pass left → pushed (no ask)<br/>never writes a first plan: Plan on the Board = one batch plan run (repo clones fast-forwarded to main first)<br/>builds a planned ticket once its deps are done<br/>one stage per active ticket without a run, up to max_concurrent (default 2)<br/>a ticket and its parts = one active ticket<br/>dispatch by ticket status · re-plans only queued tickets · active-ticket cap · stuck guard<br/>Start build (human): a planned ticket, deps done → builds now, outside the cap until done<br/>Re-plan now (human): a todo ticket with a plan → planned again now, outside the cap; review does not count toward the cap<br/>manual mode: approval after each stage<br/>writes ticket_events<br/>never starts spec/architecture]
            RQS[Requirements<br/>RQ-n status · Create tickets · Revise tickets (feedback → spec again; dropped tickets' issues → abandoned)<br/>files → limo/RQ-n after each step · Create MR<br/>Import issue: issue + comments → RQ-n (source #N) · its only ticket adopts the issue (one edited comment + status label) · several → their issues are sub-issues of it, MRs say Part of #N, closed with a list once all are finished · Revise reshapes: split → own issues under it, dropped → released, one left → adopts it · linked branch/PR (linked_work) → started.md; the ticket marked continues works on that branch and takes its PR over · issue edited after import → Bring in changes (rewrite request / Revise tickets / shown only once work started)]
            ARS[Architecture<br/>3 run buttons · push context/ to limo/architecture-n<br/>Create MR · docs · git history<br/>Review feedback: MR comments + typed → Apply feedback (revise run) → push + answer on MR + ask the repo's reviewers (or, with none set, the commenters) to review & approve<br/>revise may edit ADRs + agent docs (*.md, .claude/) · ## MR changes → engine sets MR · ## Needs you → Inbox + page]
            RT[Agent runtime<br/>claude -p per run · or Messages API loop<br/>build of > 10 steps: one session per step window<br/>plan starts with its standard docs preloaded · command output ≤ 4k chars]
            CHK[Checks<br/>QA + Docs between a build and its push · ticket_checks table<br/>scripts/qa: serve · http · run · browser (video) · check]
            APR[Approvals<br/>ApprovalGate holds a stage result as awaiting_approval · approvals table<br/>approve → result status · reject → rerun stage with note · limit → escalate]
            AUD[Context audit — on by default, kept 30 days<br/>switch: /api/context-audit · mise run audit:on/off<br/>transcript per run · report: context per turn, reads × turns re-sent, repeats]
            TA[Token audit — rules, no model<br/>ticket or RQ: high-cost runs + why (≈$) · runs · turns (gap, missed cache, tools)<br/>cache refreshes + cause · waste ≈ · what it cannot tell<br/>Analyze: work/audits/scope/ digest + runs + skills → auditor run]
            MCP[Per-run MCP endpoint<br/>run token · allowlist]
            ACT[Run activity — in memory<br/>story in plain words: Build's ▶ ✅ ⚠ ↪ ⛔ lines, its words, failed commands<br/>(kept for the whole run, latest 100 runs) · plan steps with their state<br/>live: session events · tool calls in flight · processes from /proc<br/>GET /api/runs/id/activity]
            TOOLS[Tools per agent<br/>allowlist enforced<br/>read · list · grep · write_file · edit_file · run_command<br/>Build: any path, ADRs too<br/>e2e commands (fixed ports) one at a time across runs]
            FX[fx<br/>checks · status flips]
            RH[RepoHost<br/>GitLab · GitHub<br/>GitLab: glab api (glab's login) or REST + GITLAB_TOKEN<br/>server from the repo's git URL]
            ADM[ProjectAdmin<br/>repos: add · remove · Test before add<br/>per repo: connection check · sync · default branch<br/>remove project · 409 project_busy while a run is active]
            LOG[(Event log<br/>runs · tokens · incidents<br/>ticket moves: who + why)]
        end
    end
    UI <-->|REST + SSE| RUN
    UI -->|intake · Create tickets · answers| RQS
    RQS -->|spec run: preloads + scope| RT
    UI -->|run · push · docs · history| ARS
    ARS -->|architecture run: preloads snapshot, no ADRs · write context/ only| RT
    ARS -->|run + commit context/ in| AW[(Architecture worktree:<br/>.factory/architecture/project-id/repo<br/>branch limo/architecture-n)]
    AW -->|push branch · MR via RepoHost| RH
    RQS -->|scratch-index commit + push limo/RQ-n · MR| RH
    RQS -.->|Import issue: read issue, comments, linked branch/PR| RH
    RUN -->|plans no ticket of an unmerged RQ| RQS
    UI -->|edit, versioned| AG
    RUN -->|stage run| RT
    RT -->|run succeeded: Manual mode gate| APR
    RUN -->|approve · reject · rerun| APR
    RT -->|while on: every session event| AUD
    RT -->|session open/close · every event| ACT
    MCP -->|call start/end| ACT
    UI -->|What is it doing?: poll 5 s| ACT
    AUD -->|.factory/transcripts/run.jsonl| TR[(Transcripts)]
    TR --> TA
    UI -->|Tokens page: audit · Analyze| TA
    TA -->|auditor run: digest preloaded<br/>writes only report.md| RT
    RUN -->|stuck: incident| RT
    RT -->|system = prompt.md| AG
    RT --> TOOLS
    TOOLS --> FX
    TOOLS -->|read/write, run tests| WT[(Ticket worktree per ticket:<br/>.factory/tickets/project/TKT-n<br/>branch limo/TKT-n · code<br/>latest default branch merged in before each stage, resolver run and push<br/>(uncommitted code committed first; conflicts left for Build to resolve))]
    WT -->|work/ link| WS[(Project workspace = first repo:<br/>cloned target repo on default branch<br/>context/ + shared work/)]
    WT -.->|made from the repo its plan names| RS[(More repos:<br/>.factory/repos/project/repo<br/>each with its own context/)]
    RT -->|plan: batch or multi-repo| PV[(Plan view:<br/>.factory/views/project/TKT-n or batch<br/>work link + one link per repo:<br/>the ticket's worktree, else .latest/repo =<br/>origin's latest default branch, fetched each plan<br/>writes only work/)]
    PV --> WS
    PV --> RS
    RT -->|claude -p · Agent CLI setting:<br/>Claude login or ANTHROPIC_API_KEY| CC[Claude Code CLI]
    CC -->|tool calls| MCP
    MCP --> TOOLS
    RT -->|backend api: Anthropic SDK| API[Claude API]
    RUN --> LOG
    RUN --> RH
    UI -->|Sync issues: issue sync only, no run| RUN
    UI -->|settings: repo actions| ADM
    ADM -->|fetch · ff · checkout · rm| WS
    ADM -->|RepoAccess: token may push?| RH
    RH -->|issues · MR/PR · labels ·<br/>approvals · CI| HOST[(GitLab / GitHub)]
    RH -->|GitLab without GITLAB_TOKEN:<br/>glab api --hostname server| GLAB[glab CLI<br/>its own login + host config]
    GLAB --> HOST
```
The agent context is built only from its prompt, the task and its tools: nothing from `~/.claude`.
