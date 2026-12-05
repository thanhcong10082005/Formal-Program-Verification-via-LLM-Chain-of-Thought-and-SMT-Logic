# NL và code sang specification có grounding

## Những paper nào biểu diễn được postcondition, scope và vị trí chương trình?

### Takeaway

Ưu tiên Expecto để thay free-form expression bằng DSL có kiểu và compiler; dùng nl2postcond để thiết kế state input/output và tiêu chí chống specification quá yếu; lấy cấu trúc phân rã/vị trí của AutoSpec. Không paper nào trong ba hướng này, theo bằng chứng đã đọc, giải quyết sẵn toàn bộ claim tại dòng giữa chương trình, PRE/POST, FIRST/ALL và source-span provenance của repo.

### Cited Findings

| Paper đã xác minh | Nguồn chính và code | Thành phần nên đọc |
| --- | --- | --- |
| **Expecto: Extracting Formal Specifications from Natural Language Description for Trustworthy Oracles**, Dongjae Lee, Kihong Heo, **PLDI 2026**, DOI `10.1145/3808332` | [Trang hội nghị](https://pldi26.sigplan.org/details/pldi-2026-papers/89/Expecto-Extracting-Formal-Specifications-from-Natural-Language-Description-for-Trust); [artifact tác giả](https://github.com/prosyslab/expecto-artifact) | Top-down modular specification synthesis, DSL, tree search |
| **Can Large Language Models Transform Natural Language Intent into Formal Method Postconditions?**, Madeline Endres, Sarah Fakhoury, Saikat Chakraborty, Shuvendu K. Lahiri, **FSE 2024**, arXiv ban đầu 2023 | [Trang tác giả/paper](https://nl2postcond.github.io/); [artifact FSE](https://github.com/microsoft/intent-formalization/tree/main/nl2postcondition-fse2024); [arXiv](https://arxiv.org/abs/2310.01831) | Method-level postcondition, input/output state, test-set correctness và bug-completeness |
| **Enchanting Program Specification Synthesis by Large Language Models Using Static Analysis and Program Verification**, Cheng Wen và cộng sự, **CAV 2024**, DOI `10.1007/978-3-031-65630-9_16` | [Paper tác giả trên arXiv](https://arxiv.org/html/2404.00762v1); [nhà xuất bản](https://doi.org/10.1007/978-3-031-65630-9_16); [artifact gốc được paper dẫn](https://sites.google.com/view/autospecification) | Extended loop/call graph, placeholder và validation theo component |
| **Clover: Closed-Loop Verifiable Code Generation**, Chuyue Sun, Ying Sheng, Oded Padon, Clark Barrett, **SAIV 2024**, DOI `10.1007/978-3-031-65112-0_7` | [Metadata tác giả](https://theory.stanford.edu/~barrett/pubs/SSP%2B24-abstract.html); [paper](https://arxiv.org/html/2310.17807v4); [code](https://github.com/stanford-centaur/Clover) | Consistency/reconstruction giữa code, annotations, docstrings |
| **SpecGen: Automated Generation of Formal Program Specifications via Large Language Models**, Lezhi Ma và cộng sự, **ICSE 2025**; preprint từ 2024 | [Trang hội nghị](https://conf.researchr.org/details/icse-2025/icse-2025-research-track/173/SpecGen-Automated-Generation-of-Formal-Program-Specifications-via-Large-Language-Mod); [paper](https://arxiv.org/html/2401.08807v5); [code](https://github.com/Lezhi-Ma/SpecGen-Artifact) | Generator/validator tách biệt; mutation phải dùng rất thận trọng |

- Artifact Expecto có cấu hình monolithic/top-down/tree-search và test-case ablation; hỗ trợ APPS, HumanEval+ và Defects4J. — [Artifact README, mục 3–5](https://github.com/prosyslab/expecto-artifact/blob/main/README.md)
- DSL của Expecto có predicate/function, requires/ensures, implication có precedence, quantifier và biểu thức có kiểu. Compiler dùng Lark, xây AST, type-check, optimize và chuyển qua Z3. `implies`/`=>` là toán tử DSL hợp lệ: không cần diễn đạt giả dạng Python rồi hy vọng `ast.parse` chấp nhận. — [Grammar](https://github.com/prosyslab/expecto-artifact/blob/main/expecto/src/DSL/grammar.lark); [compiler](https://github.com/prosyslab/expecto-artifact/blob/main/expecto/src/DSL/compiler.py); [type checker](https://github.com/prosyslab/expecto-artifact/blob/main/expecto/src/DSL/type_checker.py)
- nl2postcond định nghĩa ứng viên trên **input và output states của một method**, đánh giá bằng tests và khả năng phân biệt code mutants. Điều kiện luôn TRUE có thể test-correct nhưng không hữu ích; vì thế bài bổ sung bug-completeness, không chỉ tỷ lệ assertions không thất bại. — [Trang paper tác giả](https://nl2postcond.github.io/); [paper FSE, phần 2.1](https://arxiv.org/abs/2310.01831)
- AutoSpec dùng static analysis xây call graph mở rộng gồm cả functions và loops; node/spec của callee hỗ trợ tổng hợp bottom-up. Prompt đưa component đang xét và placeholder chỉ vị trí annotation. Frama-C kiểm legality, satisfiability và adequacy cho assertion đích. Paper tập trung suy spec từ program, không phải giữ nguyên nghĩa của một NL sai. — [Paper, phần 3.1–3.3 và 6](https://arxiv.org/html/2404.00762v1)
- Repo AutoSpec hiện tại mô tả **AutoSpec+**, Frama-C/WP, proof-aware decomposition, contracts/invariants/ranking functions và iterative repair. Không nên lấy tính năng/điểm của README hiện tại gán ngược cho bản CAV 2024. — [README hiện tại](https://github.com/Xidian-ICTT-GZ/AutoSpec/blob/main/README.md)

### Inferences

- Đề xuất cho repo: mượn **front-end Expecto**, chưa cần thay toàn symbolic executor. Đầu ra extractor nên là typed IR có `source_span`, `kind`, `node_id`, `phase=PRE|POST`, `visit=FIRST|ALL`, `condition`, các biểu thức/symbol trước-sau. Đây là thiết kế bổ sung của dự án, không phải schema có sẵn được paper chứng minh.
- Nhóm có thể được nhắm tới: 15 lỗi cú pháp và Boolean identity/function arity nhờ DSL/type checking; 21 lỗi timing nhờ CFG và explicit phase; 3 transition và 1 FIRST/ALL cần bổ sung state semantics. Không được cộng các số này thành tỷ lệ UNKNOWN chắc chắn giảm: một ứng viên có thể có lỗi thứ hai sau khi sửa cú pháp.
- Với `q = n // 11` tại L3, trích effect `q_post = n_pre // 11`, rồi chứng minh ánh xạ tới PRE L4 nếu cùng basic block và không có cập nhật liên quan. Không dời bừa `L→L+1`; nhánh và loop cần CFG thật. Đây là ứng dụng suy ra từ lỗi repo, không phải chức năng mà nl2postcond cung cấp sẵn.
- Đối với 7 câu “code kiểm tra/assert g”, cần route riêng tới AST/CFG checker; formal claim phải là thuộc tính về cú pháp/control flow, không phải tự đổi thành `g` luôn đúng. Các paper method-postcondition không tự giải nhóm này.

### Gaps

- nl2postcond là method-exit/input-output, không phải benchmark local PRE/POST/FIRST/ALL hay grounded assertion ở mọi dòng; chuyển sang line-level cần thiết kế và đánh giá mới.
- Không có bằng chứng trong những nguồn đã đọc rằng Expecto tự suy CFG program point cho một câu CoT. Không hứa grammar/type checking sửa được nhầm timing hoặc false guard→dead line.
- Chưa chạy các artifacts trên 15 CoT; chưa có số UNKNOWN sau adaptation. Việc các papers có evaluation riêng không cho phép dự đoán mức giảm của repo.

## Có thể gắn claim với AST hoặc CFG mà giữ nguyên CoT và code không?

### Takeaway

Có thể dùng phân tích tĩnh để **giới hạn không gian anchor**, còn LLM chỉ chọn loại phát biểu và biểu thức trong ngữ cảnh của source span. Phần tái sử dụng hữu ích nhất là typed entry/exit và validation từng đơn vị; grounding vào CFG vẫn là phần cần bổ sung riêng.

### Cited Findings

- Expecto dùng typed Python signature/parser cho APPS; Java có entry parameters/receiver, exit receiver/return. Parser chỉ chuyển representation, không cài lại logic hoặc quyết định example đúng/sai. — [README, mục 7.1–7.2](https://github.com/prosyslab/expecto-artifact/blob/main/README.md)
- `tree_search.py` kiểm type/signature của target definition; `check_well_formed` kiểm candidate bằng test examples khi có, hoặc SAT khi không có. Trong cùng file, **`State.is_grounded()` nghĩa là không còn helper definition chưa định nghĩa (`len(undefined)==0`)**, hoàn toàn khác với claim đã được gắn đúng source line/CFG node. — [Source tree_search.py, phần check_well_formed và State](https://github.com/prosyslab/expecto-artifact/blob/main/expecto/src/solvers/tree_search.py)
- AutoSpec tìm vị trí annotations và thứ tự bằng extended graph từ AST; local prompt giữ code node liên quan cùng contracts của callees. Đây là bằng chứng cho việc cho LLM context do compiler xác định, thay vì để nó tự đoán toàn bộ vị trí từ số dòng. — [Paper, phần 3.1–3.2](https://arxiv.org/html/2404.00762v1)

### Inferences

- Tại `tools/run_narrative_cot_pilot.py`, giữ nguyên `narrative` và hash; thêm bước classify source span thành STATE/EFFECT/CODE_TEST/REACHABILITY trước khi formalize. Câu không thuộc state không nên bị ép thành STATE rồi thành UNKNOWN.
- Tại `core/binding.py`, expose các anchor ứng viên theo CFG kèm biến đã defined ở PRE/POST; kiểm tên/arity/type trước audit LLM. Với assignment, reject PRE nếu vế trái chưa được gán nhưng đề xuất POST của đúng node cho bước dịch lại, không sửa câu nguồn.
- Tại `core/executor.py`, tạo snapshot symbol trước/sau statement; guard dùng symbol PRE, hậu quả dùng symbol POST. Ví dụ `b_pre > m_pre => m_post == b_pre`, không dời guard sang `b_post > m_post` sau khi đã cập nhật `m=b` vì có thể thành implication đúng rỗng.
- Với loop initialization `i=0`, biểu diễn `FIRST` ở entry hoặc POST initialization; không gán `i==0` cho ALL loop-header visits. Có thể dùng concept input/output của nl2postcond ở phạm vi một transition, nhưng đây là phép mở rộng của repo.
- Effort: typed IR + deterministic compiler nhỏ cho integer/Boolean là mức vừa; CFG anchor/phase cần mức vừa–cao; thay backend hiện tại bằng toàn Dafny/Frama-C/Expecto là mức cao và chưa cần thiết để xử lý nhóm UNKNOWN quan sát được.

### Gaps

- Không tìm được bằng chứng strong rằng artifacts nêu trên hỗ trợ nguyên hộp `source_span→line-level SSA snapshot` trên Python integer CoT. Đừng mô tả việc tái sử dụng như một drop-in replacement.
- Statement “never be triggered” vẫn cần quyết định ngữ nghĩa: không thực thi hay không phát lỗi. Có grammar/type checking không loại bỏ ambiguity này.
- SAT của formula chỉ cho biết có mô hình; test-validity chỉ khớp tests. Cả hai chưa chứng minh predicate giữ ý CoT, và không thay Query1 Reach(L) độc lập của repo.

## Làm sao tránh sửa CoT sai thành specification đúng với code?

### Takeaway

Phải khóa NL/source/code và tách **translation fidelity** khỏi **code validity**. Các vòng “mutate rồi lấy spec được verifier chấp nhận” rất dễ đổi bài toán thành sinh invariant đúng, trong khi bài toán repo là đánh giá điều model đã nói, kể cả khi điều đó sai.

### Cited Findings

- Clover có sáu consistency checks giữa docstrings, annotations và code. Một cạnh dùng deductive verification; các cạnh khác reconstruct một artifact từ artifact khác rồi so tương đương. Equivalence giữa annotations dùng formal tool; text equivalence dùng LLM, code equivalence trong thí nghiệm dùng sampled I/O. Không phải cả sáu cạnh đều là chứng minh hình thức. — [Paper, phần 3.2](https://arxiv.org/html/2310.17807v4)
- SpecGen có vòng hội thoại rồi bốn nhóm mutation (quantifier, logic, comparison, arithmetic) và chọn biến thể qua verification. Ví dụ thay quantifier hoặc quan hệ so sánh có thể làm thay ý nghĩa spec; mục tiêu là tìm specification verifiable cho Java/OpenJML, không phải giữ nguyên một CoT đóng băng. — [Paper, phần III-C](https://arxiv.org/html/2401.08807v5); [Artifact README](https://github.com/Lezhi-Ma/SpecGen-Artifact)
- Expecto đánh giá trên correct/incorrect I/O pairs và threshold số incorrect pairs bị loại; không chứng minh NL-equivalence. Artifact đã sửa compiler, nên kết quả tái chạy có thể khác submission. — [README, mục 5.1 và ghi chú RQ1/RQ4](https://github.com/prosyslab/expecto-artifact/blob/main/README.md)
- nl2postcond nhấn mạnh test correctness là cần nhưng chưa đủ; công thức `true` dễ thỏa tests nhưng không phát hiện mutant. — [Trang paper tác giả](https://nl2postcond.github.io/)

### Inferences

- **Khóa cả ba đầu vào gốc**: CoT, code, source spans; chỉ sinh representation ứng viên. Reconstructed NL/code của hướng Clover chỉ là artifact phụ để kiểm tra, không ghi đè nguyên bản. Chỉ dùng cạnh spec→NL cho conformance và formal spec-equivalence khi thật sự có cặp spec cùng nghĩa; không dùng ba artifact “đồng ý với nhau” làm bằng chứng CoT ban đầu đúng.
- Giới hạn repair SpecGen-inspired vào phép đổi **giữ ngữ nghĩa đã chứng minh** như typed implication AST, `not(BooleanExpr)` và fold min/max đúng domain. Không dùng `<→<=`, `forall→exists`, thêm guard mới hoặc làm yếu claim để đạt VERIFIED. Counterexample của code là nhãn SAI nếu bản dịch đã faithful, không phải yêu cầu “sửa cho pass”.
- Giữ hai gate: (A) NL→IR giữ nghĩa, phase, guard và domain; (B) code→SMT kiểm validity/nonvacuous reachability. Gate A không được chấp nhận chỉ vì gate B pass. Chọn among-candidates theo conformance, không theo chỉ tiêu càng nhiều VERIFIED càng tốt.
- Candidate tests nên gồm **negative semantic controls**: mất nhánh, đảo dấu, PRE↔POST, FIRST↔ALL, dùng guard hậu cập nhật, TRUE tautology. Dùng mutation để kiểm tra checker bắt sai dịch thay vì để mutate source claim thành dễ chứng minh.
- Thứ tự đọc/áp dụng trong phạm vi grounding: Expecto DSL/compiler trước; nl2postcond cho state/evaluation design; AutoSpec cho static-analysis context; Clover cho kiểm vòng; SpecGen chủ yếu là ví dụ về verifier-feedback có rủi ro phải giới hạn. Agent semantic-fidelity đang đánh giá Monty, có thể là phương pháp fidelity trực tiếp hơn Clover.

### Gaps

- Fidelity NL không được giải quyết bằng SMT đơn thuần; LLM-based conformance vẫn có false positives/false negatives. Không paper nào ở đây cấp một guarantee tuyệt đối rằng repair giữ nghĩa của CoT tùy ý.
- Code/annotations/docstrings được phép sinh lại trong thiết lập Clover; chuyển sang immutable-CoT là adaptation cần đánh giá riêng, không lấy acceptance rate của Clover làm dự báo cho repo.
- Không đủ cơ sở để cho rằng thu nhỏ UNKNOWN tự nó cải thiện chất lượng. Cần đo thêm tỷ lệ dịch sai được chấp nhận, recall của claim SAI, và giữ cùng cohort/reference/UNKNOWN→FALSE policy khi so metrics.
