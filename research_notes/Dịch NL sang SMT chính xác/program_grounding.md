# Ràng buộc IR và grounding khi dịch NL sang SMT

## Paper nào áp dụng trực tiếp nhất?

### Takeaway
Ưu tiên chuyển các ràng buộc có thể xác định bằng code sang bộ sinh/kiểm tra có cấu trúc: grammar, tập ID hợp lệ, scope, kiểu và region. Các paper dưới đây hỗ trợ hướng này; chúng không chứng minh rằng một IR hợp lệ luôn diễn đạt đầy đủ và đúng NL gốc.

### Cited Findings
- **PICARD — Scholak, Schucher, Bahdanau, EMNLP 2021.** Incremental parsing rejects inadmissible decoder tokens. SQL guards validate identifiers and table/alias scope against an input schema. The paper explicitly leaves some extra type-consistency checks to future work. Thus cite it for early syntax/schema/scope enforcement, not a general guarantee of NL semantic equivalence. Evaluation is text-to-SQL, not SMT or program-state claims. [Primary paper](https://aclanthology.org/2021.emnlp-main.779.pdf), sections 2.1–2.3.
- **Synchromesh — Poesia et al., ICLR 2022.** Completion Engines encode target-language constraints on partial outputs; Constrained Semantic Decoding ensures generated programs satisfy the implemented constraints. Examples include syntax, identifier scope, types and context constraints in SQL, Vega-Lite and SMCalFlow. Target Similarity Tuning separately addresses choosing relevant examples. The guarantee is membership in the valid language defined by the engine; conceptual intent mistakes remain distinct from implementation mistakes. [Primary paper](https://www.microsoft.com/en-us/research/wp-content/uploads/2022/01/csd_arxiv.pdf), sections 1 and 3.
- **Grammar-Constrained Decoding for Structured NLP Tasks without Finetuning — Geng et al., EMNLP 2023.** Input-dependent grammars change the allowed output language for each instance. Experiments cover information extraction, entity disambiguation and constituency parsing. This supports constraining model selections to an input-specific catalog rather than allowing invented identifiers. [Primary publication](https://aclanthology.org/2023.emnlp-main.674/).
- **Beyond Postconditions / NL2Contract — Richter and Wehrheim, arXiv 2510.12702v1, 2025.** Generates both preconditions and postconditions from function signature/docstring with implementation hidden. Its evaluation separately considers contract soundness and ability to distinguish buggy behavior; preconditions reduce false alarms caused by invalid inputs. The authors criticize implementation-consistency refinement because it can absorb buggy implementation behavior into the specification. This is their characterization, not a universal impossibility theorem about refinement. [Primary paper](https://arxiv.org/html/2510.12702v1), sections 3, 5, 8.
- **SpecGen — Ma et al., arXiv 2401.08807v2, 2024.** Uses conversational verifier feedback, followed by operator mutations and heuristic selection of specifications that verify. It reports verifiable specifications for 279/385 programs. Its goal is actual-program specification inference, not faithful preservation of possibly false input prose. Borrow diagnostic-guided repair cautiously; adopting “mutate until it verifies” directly would change this project’s task. [Primary paper](https://arxiv.org/html/2401.08807v2), sections III-B and III-C.

### Inferences
- For the current pipeline, Synchromesh and input-dependent GCD are the strongest engineering precedents for finite catalog IDs and a typed target language. PICARD supplies the incremental-validation pattern.
- NL2Contract is particularly useful for preserving explicit input assumptions and evaluating completeness separately from solver success. Its hidden-implementation setup is not a drop-in replacement here: this task needs source code to resolve program points, but should restrict code-derived information from rewriting what CoT asserted.
- A compiler/type/grammar check can reject malformed or invalidly scoped IR; it cannot decide which of two individually valid regions the original sentence intended.

### Gaps
- These papers do not evaluate this exact combination of frozen narrative CoT, per-line PRE/POST, non-vacuous unreachable semantics and UNKNOWN→FALSE scoring.
- No supported claim that any of these methods gives the “least possible” error on this project, or that their published gains transfer quantitatively.

## Cách ánh xạ vào các UNKNOWN đã quan sát?

### Takeaway
Đây là đề xuất thiết kế suy ra từ các paper và các nhóm lỗi người dùng đã cung cấp; không phải kết quả ablation đã chạy. Không cần sửa CoT gốc hoặc bỏ câu khó.

### Cited Findings
- Early constrained generation can prevent invalid target-language structures rather than repair them only after a full output has been generated. [PICARD](https://aclanthology.org/2021.emnlp-main.779.pdf); [Synchromesh](https://www.microsoft.com/en-us/research/wp-content/uploads/2022/01/csd_arxiv.pdf).
- Grammars may be instantiated from the current input, providing a precedent for limiting candidates to an input-specific set. [Geng et al.](https://aclanthology.org/2023.emnlp-main.674/).
- Input assumptions and bug-discriminating strength are separate quality considerations for inferred specifications. [NL2Contract](https://arxiv.org/html/2510.12702v1).

### Inferences
1. **Exact evidence: replace copied strings with span IDs.** Trusted preprocessing stores immutable offsets into the full original CoT. The model selects `span_id` or an allowed range of span IDs; the renderer retrieves exact evidence. Overlapping spans must be possible when a clause depends on earlier context. This structurally avoids the observed 21 substring failures but does not guarantee that the selected span supports the predicate. The exact number recoverable as correct predictions is unknown.
2. **Program grounding: select catalog IDs instead of inventing line numbers.** Generate finite `point_id`, `region_id`, variable and phase candidates from the AST. A TRANSITION chooses one complete region object; its start/end/allowed snapshots are supplied by trusted code. A state point excludes function-definition line 1. Keep legitimate PRE and POST choices distinct. Incorrect semantic selection of an existing ID must remain detectable.
3. **Discriminated IR grammar.** A `kind` selects one schema: only TRANSITION accepts a region/end point, only CONTROL accepts controller fields; predicates are constrained by sorts/operator arity and known variables. Structural field omissions are deterministic normalization only when meaning is unchanged; do not change a comparison, negate a formula or add a domain assumption merely to obtain a proof.
4. **Many bundles per CoT, not one unbounded bundle.** Extract a coverage ledger of factual clauses before grounding, carrying explicit antecedents and cross-sentence referents. Compile each small bundle independently. Track every factual span as translated, structurally descriptive, or genuinely unsupported, with an explanation. This addresses the observed 18 cap failures without dropping meaning. Splitting alone is unsafe if “if”, “otherwise”, “only if”, negation or a previous assumption becomes detached.
5. **Bounded repair from admissibility diagnostics.** Feed syntax/schema/type/catalog diagnostics to the translator before verification. Preserve original predicate polarity and scope. Do not give program-truth verdicts/counterexamples to a loop that changes what the CoT meant until the result passes SMT. A FALSE CoT must still have a valid translation that SMT can refute.
6. **API feasibility caveat.** PICARD/CSD-style token-level enforcement needs decoder/logit access or an endpoint offering appropriate constrained decoding. The currently observed `json_object` setting is not evidence of per-instance grammar/type enforcement. With a black-box endpoint, finite-choice stages and local validators with bounded repair are an implementable approximation, with weaker guarantees.

### Gaps
- The error counts are observed categories in an incomplete run, not estimates of recoverable TRUEs. Multiple latent errors can remain after the first failing compiler check is fixed.
- Need an experiment to compare span/catalog constraints against a plain prompt, and clause decomposition against the single whole-CoT bundle. Do not tune and claim held-out performance on the same 235 examples.

## Có thể kết luận giảm UNKNOWN là dịch đúng nghĩa không?

### Takeaway
Không. Cần đánh giá riêng tính hợp lệ của IR, độ phủ các phát biểu, độ trung thành nghĩa và kết quả SMT. Chỉ tăng tỷ lệ compiler-pass có thể tạo thêm TRUE do thiếu ý.

### Cited Findings
- Synchromesh distinguishes conceptual intent errors from implementation errors, and its constrained decoder enforces the constraints actually implemented by its completion engine. [Primary paper](https://www.microsoft.com/en-us/research/wp-content/uploads/2022/01/csd_arxiv.pdf).
- NL2Contract evaluates soundness separately from bug-discriminating strength instead of using only whether the implementation passes a generated contract. [Primary paper](https://arxiv.org/html/2510.12702v1).
- SpecGen deliberately seeks specifications verifiable against a program, making its acceptance criterion different from the frozen-false-prose preservation required here. [Primary paper](https://arxiv.org/html/2401.08807v2).

### Inferences
- Lock a small independently reviewed translation set with clause spans, antecedents, target points/regions, phase and intended predicate. Include correct and false CoT, zero/negative loop bounds, unreachable code, test-description versus truth assertion, and cross-sentence “otherwise”.
- Report stage-wise rates: extraction coverage; valid IR; valid grounding; faithful translation on reviewed samples; solver decision coverage; final F1 with UNKNOWN→FALSE. Also show FALSEs actually refuted versus negative predictions caused by UNKNOWN.
- Hold the evaluation unit constant when measuring gains. Compare atomized-then-aggregated whole-CoT against old whole-CoT, and excerpt against excerpt. Do not attribute the full 72→250 score difference to a model defect when the unit, distributions and development/evaluation roles changed.
- Prevent a dangerous shortcut: using AST to find possible locations is appropriate; choosing the predicate that is true in AST instead of the predicate the CoT stated would invalidate the alignment task.

### Gaps
- A fully independent semantic oracle for arbitrary NL is absent. Back-translation or another LLM audit supplies evidence, not a proof of equivalence.
- Constrained decoding does not guarantee higher downstream semantic quality for every task. A related caution is Grammar-Aligned Decoding (NeurIPS 2024), which demonstrates distribution distortion in ordinary grammar-constrained decoding and proposes ASAp; this is an auxiliary limitation, not a measured fix for this pipeline. [Primary publication](https://proceedings.neurips.cc/paper_files/paper/2024/hash/2bdc2267c3d7d01523e2e17ac0a754f3-Abstract-Conference.html).

### Bổ sung theo yêu cầu mới: thay module dịch hiện tại bằng kiến trúc khác

**Mục tiêu mới:** tìm ứng viên thay module CoT→typed-IR hiện tại, không chỉ vá lỗi từng field. Các đề xuất dưới đây là kiến trúc để thử nghiệm, chưa phải tuyên bố hiệu quả hơn trên 250 CoT.

| Ứng viên | Input → output thực tế | Backend SMT | Có sẵn PRE/POST và vị trí trong code? | Huấn luyện / khả năng dùng ngay |
|---|---|---|---|---|
| NL2Contract-style contract inference | Chữ ký hàm + mô tả NL → hàm Python biểu diễn precondition và postcondition | Paper dùng CrossHair để kiểm tra contract | Có pre/post ở mức **hàm**, không có bộ chuyển đổi sẵn cho mọi STATE/CODE_TEST/CONTROL/UNREACHABLE tại dòng tùy ý | Prompting trên LLM có sẵn, không cần fine-tune trong đánh giá; artifact của paper chưa xác minh được để cài trực tiếp |
| Synchromesh / input-dependent-grammar semantic parser | NL + ngữ cảnh có cấu trúc → chương trình thuộc target DSL đã định nghĩa bằng grammar và Completion Engine | Có thể chọn DSL assertion/SMT hoặc compiler xác định tới SMT | PRE/POST/region phải được **thiết kế trong DSL/engine**, không tự có từ paper | CSD không fine-tune LLM; TST có mô hình chọn ví dụ riêng. Cần Completion Engine riêng và decoder/API phù hợp; GCD có implementation công khai đã xác minh |
| NL → Dafny contract → Dafny verifier | Prototype nhận yêu cầu NL + ví dụ → Dafny specification, rồi sinh implementation và proof | Dafny→Boogie→Z3 | Dafny có contract và assertion, nhưng nguồn Python và điểm nội bộ cần ánh xạ/chuyển đổi đáng tin cậy | Prompting/few-shot + feedback, không phải phương pháp fine-tuning; prototype nghiên cứu, chưa xác minh repo công khai của chính paper |

**Nguồn đã xác minh và điều cần tránh suy diễn:**

- **NL2Contract:** Cedric Richter, Heike Wehrheim. *Beyond Postconditions: Can Large Language Models infer Formal Contracts for Automatic Software Verification?* (2025), [arXiv:2510.12702v1](https://arxiv.org/abs/2510.12702). Section 10 chỉ nêu kế hoạch công bố implementations/data ở Zenodo; không nên ghi “có package/repo NL2Contract dùng ngay”. Paper dùng NL từ signature/docstring, giấu implementation để suy diễn yêu cầu độc lập. Với CoT của dự án, cần giữ nguyên điều kiện mà CoT nói, không được tự bổ sung precondition để tránh counterexample. Nguồn công cụ CrossHair nằm trong bibliography, [repository chính thức](https://github.com/pschanely/CrossHair). Đây là backend hiện hữu, không phải bằng chứng availability của toàn NL2Contract.
- **Synchromesh:** Gabriel Poesia, Oleksandr Polozov, Vu Le, Ashish Tiwari, Gustavo Soares, Christopher Meek, Sumit Gulwani. *Synchromesh: Reliable Code Generation from Pre-trained Language Models* (ICLR 2022), [paper gốc](https://www.microsoft.com/en-us/research/wp-content/uploads/2022/01/csd_arxiv.pdf). Không xác minh được public repository của chính Synchromesh trong lượt này; không dùng URL suy đoán. Thay thế bằng implementation đã xác minh của phương pháp gần: Saibo Geng, Martin Josifoski, Maxime Peyrard, Robert West, *Grammar-Constrained Decoding for Structured NLP Tasks without Finetuning* (EMNLP 2023), [paper](https://aclanthology.org/2023.emnlp-main.674/), [repo tác giả GCD](https://github.com/epfl-dlab/GCD). README repo có thư mục source/tests, MIT license và liên kết Transformers-CFG, cùng EBNF/HuggingFace integration. Public code không có nghĩa đã tích hợp trực tiếp TokenLab hoặc scoped-CoT DSL.
- **Dafny prototype:** Yue Chen Li, Stefan Zetzsche, Siva Somayyajula. *Dafny as Verification-Aware Intermediate Language for Code Generation* (2025), [arXiv:2501.06283v1](https://arxiv.org/html/2501.06283v1). Prototype đồng thuận specification với người dùng rồi mới sinh implementation; có kiểm tra vòng NL→Dafny→NL, nhưng việc so hai bản Dafny là **LLM judge**, chưa phải symbolic equivalence. HumanEval: prototype pass 77%, native Python Claude Sonnet 3.5 86%; phương án fallback khoảng 88%. Đây là code-generation pass rate, **không phải** độ chính xác dịch CoT→SMT hay F1 alignment. Không thấy public implementation link của prototype trong primary paper; không suy từ Dafny open source rằng prototype cũng sẵn. [Dafny reference chính thức](https://dafny.org/v3.10.0/DafnyRef/DafnyRef) xác nhận verifier dùng Boogie và Z3.

**Khuyến nghị kiến trúc để benchmark:**

1. Nếu vẫn giữ đúng tác vụ per-line reasoning và muốn giảm lỗi hình thức/grounding bằng xây dựng: chọn **grammar-guided semantic parser với DSL phạm vi nhỏ**, thay cả cơ chế “sinh JSON tự do → nhiều vòng repair/audit” bằng “sinh chương trình chỉ trong không gian hợp lệ”. Đây vẫn cần một DSL/IR nhưng khác ở thuật toán sinh và ràng buộc, không phải đổi tên JSON. Không giả định semantic fidelity được giải quyết.
2. Nếu muốn thử một representation phổ biến hơn và dùng API black-box: chọn **NL2Contract-style Python contract translator** làm module thay thế trong một nhánh thử nghiệm. Trước hết đo riêng các claim state/transition có scope rõ. Chưa coi nó bao phủ toàn bộ CoT với điều khiển/unreachable.
3. **Dafny là hướng thay backend/kiến trúc lớn**, không phải lựa chọn đầu tiên chỉ để chữa substring/schema errors. Đưa thêm Python→Dafny tạo thêm nghĩa vụ tương đương; không được cho LLM viết lại chương trình gốc sao cho phù hợp CoT. Kiểu counterfactual “CoT sai nhưng SMT phải refute” cũng khác hẳn mục tiêu sinh verified implementation của prototype.

**Điều kiện bảo toàn tác vụ:** predicate và antecedent phải lấy từ CoT gốc, dù sai; code chỉ cung cấp grounding/semantics của chương trình cần đối chiếu. Giữ một fingerprint CoT/claim set và chấm coverage tương tự giữa các module. Không chọn ứng viên chỉ vì verifier trả UNSAT. Bằng chứng hiệu quả hơn phải tới từ một phép so sánh cùng CoT, cùng đơn vị chấm, cùng nhãn và cùng chính sách UNKNOWN→FALSE.
