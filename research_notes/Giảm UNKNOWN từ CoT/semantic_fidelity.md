# Kiểm tra fidelity và repair với CoT bất biến

## Có thể repair bản hình thức hóa mà giữ nguyên lời CoT không?

### Takeaway

Có hai hướng sát nhu cầu: repair theo chẩn đoán từng tầng trong **Faithful Autoformalization via Roundtrip Verification and Repair**, và giữ/bỏ bản sửa bằng pairwise comparison cùng backtracking trong **LOGIC-LM++**. Chúng sửa biểu diễn, không yêu cầu viết lại input NL, nhưng không chứng minh bản dịch cuối cùng đúng nghĩa tiếng Anh. [Roundtrip v3](https://arxiv.org/html/2604.25031v3), [LOGIC-LM++](https://arxiv.org/html/2407.02514v2).

### Cited Findings

- **Ưu tiên cao nhất: Faithful Autoformalization via Roundtrip Verification and Repair — Daneshvar Amrollahi, Jerry Lopez, Clark Barrett, arXiv:2604.25031; v3 ngày 21-09-2026.** Đây là preprint, chưa xác minh venue accepted; repo tự mô tả ARR submission. Mô hình đi từ NL gốc → formalization F1 → NL dựng lại → F2; SMT kiểm tra F1 tương đương F2. Nếu không tương đương, diagnoser xác định tầng sai đầu tiên và repair đúng tầng; sửa một tầng làm vô hiệu hóa các artifact phía sau. Tác giả tách syntax/type correction khỏi equivalence và thừa nhận nhiều tầng có thể giữ cùng một lỗi. Thực nghiệm là luật thành văn, không phải grounding Python/CFG. [Paper v3, §3–4 và Limitations](https://arxiv.org/html/2604.25031v3).
- **Code Roundtrip có thật**, Python/Z3, dữ liệu và schema cho hai miền, các ablation no-repair/random/regenerate/scoped, các prompt `roundtrip_promptNL2SMT.txt`, `roundtrip_promptSMT2NL.txt`, `diagnosis_prompt.txt`, repair từng arrow; `src/z3_checker.py`, `src/roundtrip_processor.py` và thư mục `src/repair/` là điểm đọc code phù hợp. NLI dùng BART-large-mnli, không phải chứng minh hình thức. README và paper v3 khác cách mô tả gộp NLI drift; cần pin commit và rà lại analyzer trước khi tái lập chỉ số, không coi README là số liệu paper mới nhất. [Official code](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization), [README](https://raw.githubusercontent.com/daneshvar-amrollahi/roundtrip-autoformalization/main/README.md).
- **LOGIC-LM++: Multi-Step Refinement for Symbolic Formulations — Shashank Kirtania, Priyanshu Gupta, Arjun Radhakrishna, NLRSE workshop tại ACL 2024, tr.56–63.** Paper cho ví dụ sửa cú pháp làm đảo nghĩa một phát biểu phủ định. Nó bổ sung NL problem/question gốc vào refinement, để LLM so sánh cặp bản symbolic cũ/mới với ý định gốc, và backtrack khi bản mới không tốt hơn. Evaluation báo execution rate riêng execution accuracy; cải thiện parser không đồng nghĩa cải thiện semantic correctness. Đây là logical QA, chưa có cơ chế program-point/SSA và pairwise judge vẫn là LLM. [Proceedings metadata](https://aclanthology.org/2024.nlrse-1.6/), [Full method §3](https://arxiv.org/html/2407.02514v2).
- **Logic-LM: Empowering Large Language Models with Symbolic Solvers for Faithful Logical Reasoning — Liangming Pan, Alon Albalak, Xinyi Wang, William Yang Wang, Findings of EMNLP 2023.** Solver-error feedback được đưa về self-refiner để sửa symbolic formulation. Paper phân biệt executable rate với accuracy của các mẫu chạy được; thêm vòng repair vẫn tăng executable rate trong khi accuracy sớm bão hòa. Vì feedback thực thi chủ yếu nói bản dịch hợp lệ, nó không đủ xác nhận câu NL được dịch đúng. [Paper §3.3,4.4](https://arxiv.org/html/2305.12295), [Venue](https://aclanthology.org/2023.findings-emnlp.248/), [Official code](https://github.com/teacherpeterpan/Logic-LLM).

### Inferences

- **Đề xuất áp dụng, chưa phải kết quả paper trên repo này:** giữ SHA256 CoT và source spans; thêm `repair_target` theo nhóm parser/type, anchor/phase/visit, branch scope, translation-kind hoặc audit. Chỉ sửa field được chẩn đoán sai; không regenerate CoT. Đây là chuyển cơ chế scoped repair của Roundtrip và backtracking của Logic-LM++ sang pipeline đang có. [Cơ sở phương pháp](https://arxiv.org/html/2604.25031v3), [backtracking](https://arxiv.org/html/2407.02514v2).
- Chặn các lỗi xác định được trước khi dùng LLM: `implies`/Boolean AST, typed `is False`, min/max arity và biến chưa khởi tạo. Sau đó mới dùng repair có ngữ cảnh `[input_domain, kind, anchor, PRE/POST, FIRST/ALL, branch guard]`. Việc schema có các field này là thiết kế đề xuất cho repo, không phải tính năng đã có sẵn trong các paper trên. [Nguồn phạm vi Roundtrip](https://arxiv.org/html/2604.25031v3).
- Nếu sửa expression hoặc anchor, phải dựng lại back-translation/audit phía sau; cache audit cũ không còn chứng minh được bản mới. Điều này trực tiếp theo quy tắc invalidating downstream artifacts của Roundtrip. [Paper §4.2](https://arxiv.org/html/2604.25031v3).

### Gaps

- Chưa tìm được official code link của **Logic-LM++** từ paper/Anthology/search đã kiểm tra; không nên tự đoán repository hoặc ghi “có code” chắc chắn. [Paper](https://aclanthology.org/2024.nlrse-1.6/).
- Không paper nào trong nhóm này triển khai sẵn phase/CFG binding cho các claim Python của repo. Transfer cần đánh giá riêng; chính Roundtrip không khẳng định kết quả luật thành văn chuyển thẳng sang code. [Limitations](https://arxiv.org/html/2604.25031v3).

## Điều gì ngăn repair làm yếu claim cho đến khi VERIFIED?

### Takeaway

Roundtrip và backtracking cung cấp tín hiệu bổ sung cho fidelity; không tín hiệu nào biến `VERIFIED` thành bằng chứng bản dịch đúng NL. Cần tách objective “dịch đúng CoT, kể cả khi CoT sai” khỏi objective “code thỏa claim”. [Roundtrip](https://arxiv.org/html/2604.25031v3), [Logic-LM](https://arxiv.org/html/2305.12295).

### Cited Findings

- Roundtrip nêu rõ hai formalization có thể tương đương nhưng cùng bỏ một conjunct; formal consistency chỉ là điều kiện cần theo phương pháp, không đủ cho fidelity. Diagnoser dùng LLM, và hiệu quả scoped repair phụ thuộc model chẩn đoán: không phải mọi cấu hình đều thắng regeneration. [Paper v3 §3,7, Limitations](https://arxiv.org/html/2604.25031v3).
- **Do LLMs Game Formalization? Evaluating Faithfulness in Logical Reasoning — Kyuhee Kim, Auguste Poiroux, Antoine Bosselut, 2026.** Official repository ghi VerifAI-2 Workshop tại ICLR 2026; arXiv:2604.19459 có ngày 21-04-2026. Paper so sánh sinh chung với hai tầng khóa formalization trước proof; vẫn quan sát một số proof-stage tự thêm axiom, còn lỗi dịch ngay tầng đầu có thể nhất quán nội bộ và không bị kiểm tra diff phát hiện. Không được diễn giải nghiên cứu thành “mọi model luôn gaming”; tác giả không thấy gaming có hệ thống trong unified setting. [Paper](https://arxiv.org/html/2604.19459v1), [Official code/venue statement](https://github.com/koreankiwi99/formalization-gaming).
- Paper gaming phân loại lỗi connective, negation, quantifier, direction, scope, predicate, entity, argument order, fabricated axiom, omitted premise và dropped antecedent. LLM-as-judge vẫn có false positive/negative, nên syntax/compile success và lời judge không tương đương fidelity được chứng minh. [Taxonomy và evaluator validation](https://arxiv.org/html/2604.19459v1).
- **SatLM — Ye, Chen, Dillig, Durrett, NeurIPS 2023** là nền tảng NL→declarative specification→solver, có official code. Bảo đảm đúng của solver được phát biểu tương đối với parsed specification; không phải bảo đảm specification phản ánh nguyên văn NL. Đây là paper nền, không phải giải pháp cụ thể cho PRE/POST/CFG hoặc auditing bản dịch. [Paper](https://arxiv.org/html/2305.09656), [Proceedings](https://proceedings.neurips.cc/paper_files/paper/2023/hash/8e9c7d4a48bdac81a58f983a64aaf42b-Abstract-Conference.html), [Code](https://github.com/xiye17/SAT-LM).

### Inferences

- **Giới hạn repair:** lỗi parser/type/undefined name có thể mở repair; một counterexample đã xác nhận cho bản dịch faithful phải kết thúc bằng SAI. Không cho repair dùng counterexample như mục tiêu để biến câu CoT sai thành claim đúng code. Ràng buộc này là thiết kế đề xuất của chúng ta, không phải theorem do các paper chứng minh. [Vấn đề verification gap](https://arxiv.org/html/2604.19459v1).
- Với hai formalization của cùng evidence, kiểm tra tương đương dưới signature/types và input domain cố định. Metadata `kind/phase/anchor/visit` cần được kiểm tra hoặc mã hóa vào nghĩa, không chỉ so sánh Boolean text. Không thêm giả định mới hoặc antecedent làm mệnh đề rỗng chỉ để đạt UNSAT. [Cơ sở equivalence under schema](https://arxiv.org/html/2604.25031v3).
- Tránh lấy toàn bộ code invariants đã biết làm điều kiện tương đương NL: hai phát biểu khác nghĩa có thể đều true trên chương trình và trông tương đương chỉ vì conditioning quá mạnh. Cần kiểm tra fidelity với evidence gốc và kiểm tra correctness trên reachable executions thành hai bước riêng. [Giới hạn “correct with respect to parsed specification”](https://arxiv.org/html/2305.09656).
- Có thể thêm negative controls giữ nguyên CoT: bỏ guard, đổi FIRST→ALL, PRE↔POST, phủ định, hằng False hoặc guard→unreachable. Repair/audit phải nhận ra bản dịch xấu thay vì tự tin cho pass. Đây là adaptation từ taxonomy, không có % hiệu quả được paper bảo đảm. [Taxonomy](https://arxiv.org/html/2604.19459v1).

### Gaps

- NL không có formal reference nghĩa duy nhất trong phương pháp Roundtrip; cùng lỗi của translator/back-translator vẫn có thể ổn định. Giảm UNKNOWN không đồng nghĩa tăng fidelity hoặc phát hiện CoT sai. [Limitations](https://arxiv.org/html/2604.25031v3).
- Các nguồn này không chứng minh bộ quy tắc nào tự động phân biệt toàn bộ câu “code tests/asserts g” với “g always holds” trong CoT Python tự nhiên. Không nên hứa sửa trọn 7 trường hợp code-description của repo bằng LLM audit. [Phạm vi logical reasoning](https://aclanthology.org/2023.findings-emnlp.248/), [phạm vi statutes](https://arxiv.org/html/2604.25031v3).

## Đánh giá giảm UNKNOWN mà không tạo lợi thế từ đổi cohort hoặc nhãn như thế nào?

### Takeaway

Tách metric fidelity, syntax executability, grounding và end-to-end label; freeze CoT/cohort và lưu tất cả phiên bản repair. **∀uto∃val** hữu ích cho một bộ kiểm tra bổ sung có formal ground truth và cân bằng, không thay thế trực tiếp bằng chứng trên CoT tự nhiên đang giữ cố định. [∀uto∃val](https://arxiv.org/html/2403.18327), [Logic-LM phân biệt execution/accuracy](https://arxiv.org/html/2305.12295).

### Cited Findings

- **∀uto∃val: Autonomous Assessment of LLMs in Formal Synthesis and Interpretation Tasks — Rushang Karia, Daniel Bramblett, Daksh Dobhal, Pulkit Verma, Siddharth Srivastava.** Preprint arXiv:2403.18327 năm 2024; có conference paper ICLR 2025 ở link proceedings. Phương pháp sinh formal expressions bằng context-free grammar, chạy formal→NL→formal, dùng verifier đánh giá truth maintenance; release có logic mệnh đề, FOL và regex. Nó bắt đầu từ formal expressions có nghĩa đã biết, khác khởi đầu bằng CoT tự do của người dùng. [ArXiv metadata](https://arxiv.org/abs/2403.18327), [Full preprint](https://arxiv.org/html/2403.18327), [ICLR 2025 proceedings](https://proceedings.iclr.cc/paper_files/paper/2025/file/1a7a22152cd21f0ca3c0f8139bb32905-Paper-Conference.pdf).
- Official code có dataset generator, prompts, formal-equivalence results và Docker; README hiện dùng một tên paper dài hơn bản arXiv 2024. Nên cite đúng title theo version được chọn, không trộn năm và tiêu đề giữa versions. [Official repository](https://github.com/AAIR-lab/auto-llm-assessment), [README](https://raw.githubusercontent.com/AAIR-lab/auto-llm-assessment/main/README.md).
- Roundtrip phân biệt ablation không repair, random stage, regeneration và diagnosis-scoped repair trên cùng initial pass; phương pháp đánh giá này giúp tách lợi ích chẩn đoán khỏi số lần gọi LLM. [Paper v3 §6.3](https://arxiv.org/html/2604.25031v3).

### Inferences

- Áp dụng một ablation trên cùng 72 đoạn: no-repair; deterministic normalization; typed-phase/CFG repair; thêm roundtrip; thêm pairwise/backtracking. Mỗi nhánh giữ cùng source span/claim IDs và initial candidates, log per-stage errors và budget như nhau. Đây là đề xuất thực nghiệm cho repo, không phải kết quả của các paper. [Ablation rationale](https://arxiv.org/html/2604.25031v3).
- Báo riêng: parse/type rate, provenance pass rate, grounding validity, fidelity trên một mẫu có nhãn semantic độc lập, coverage, Accuracy/Macro-F1 theo chính sách UNKNOWN→FALSE đang dùng, false-accept rate của các negative controls, số request/latency. Không “tăng coverage” bằng cách loại các claim khó ra khỏi denominator. [Motivation execution ≠ semantic accuracy](https://arxiv.org/html/2305.12295).
- Có thể dùng ý tưởng ∀uto∃val tạo một regression suite bổ sung gồm known typed IR → các paraphrase có kiểm soát, với lỗi PRE/POST/guard/negation và các claim sai có chủ đích. Suite này để hiệu chỉnh extractor/auditor, không chỉnh 15 CoT gốc và không để solver verdict trên code làm nhãn fidelity. [Nguồn phương pháp đánh giá](https://arxiv.org/html/2403.18327).

### Gaps

- Chưa có số liệu paper nào cho mức giảm UNKNOWN dự kiến trên 55 trường hợp của repo. Không chuyển điểm cải thiện logic-QA/statutes/Lean thành dự đoán % cho Python-CoT.
- Paper fidelity cho legal text và AutoEval không đánh giá trực tiếp grounding theo CFG/SSA ở chương trình Python; cần phối hợp nghiên cứu program-spec từ researcher khác.
- OpenReview forum của AutoEval gặp browser verification; dùng arXiv, official proceedings và repository để kiểm tra thay vì suy từ snippets.
