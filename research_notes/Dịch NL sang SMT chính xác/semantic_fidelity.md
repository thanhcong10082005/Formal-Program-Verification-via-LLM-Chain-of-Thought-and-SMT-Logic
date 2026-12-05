# Semantic fidelity khi dịch CoT sang logic

Rà soát nguồn gốc ngày 2026-12-06. Phạm vi: giữ nguyên CoT, kể cả câu sai; chỉ sửa bản dịch. Không chạy TokenLab hoặc benchmark. Các đề xuất áp dụng bên dưới là suy luận thiết kế cho repo, không phải tính năng đã chứng minh trên dữ liệu Python của repo.

## Solver chạy được có đồng nghĩa dịch đúng nghĩa không

### Takeaway

Không. SATLM đặt bảo đảm ở suy luận từ specification đã được parse, không bảo đảm specification giữ đúng ý NL. Vì vậy mục tiêu cần tách thành syntax/type validity, faithful translation, và code verification. [SATLM, NeurIPS 2023](https://papers.nips.cc/paper_files/paper/2023/hash/8e9c7d4a48bdac81a58f983a64aaf42b-Abstract-Conference.html)

### Cited Findings

- **SATLM: Satisfiability-Aided Language Models Using Declarative Prompting**, Xi Ye, Qiaochu Chen, Isil Dillig, Greg Durrett, NeurIPS 2023. Model sinh declarative task specification rồi automated prover suy đáp án. Bảo đảm đáp án được mô tả rõ là tương đối với parsed specification. Đây là cơ sở cho việc giữ SMT làm backend nhưng không lấy SAT/UNSAT làm chứng nhận fidelity của NL→IR. [Publisher](https://papers.nips.cc/paper_files/paper/2023/hash/8e9c7d4a48bdac81a58f983a64aaf42b-Abstract-Conference.html), [paper PDF](https://proceedings.neurips.cc/paper_files/paper/2023/file/8e9c7d4a48bdac81a58f983a64aaf42b-Paper-Conference.pdf), [official code](https://github.com/xiye17/SAT-LM).
- **Beyond Solver Verdicts: Generative Reward Models for Autoformalization**, arXiv preprint 2609.11085v1, 10-09-2026. Định nghĩa verdict-preserving unfaithfulness: candidate hợp lệ, cùng verdict với reference nhưng không tương đương reference. Mô hình verifier được huấn luyện bằng nhãn tương đương hai chiều từ Z3 và hard negatives; inference không cần reference. Paper giới hạn mục tiêu vào reference-equivalence dưới signature tương thích, không phải đầy đủ mọi cách hiểu NL. Benchmark chính loại parse failure/unknown, nên kết quả không chứng minh giảm các UNKNOWN kiểu compiler hiện tại của repo. [Primary full text, §3–5 và limitations](https://arxiv.org/html/2609.11085v1).

### Inferences

- Với repo, đừng chọn repair vì nó làm claim VERIFIED. Một bản dịch thay đổi dấu so sánh hoặc bỏ conjunct có thể cho cùng verdict nhưng sai nghĩa. Nên dùng diagnostics của parser/type/scope để sửa front-end, rồi một kiểm tra fidelity độc lập trước code verifier. Đây là ứng dụng nguyên tắc conditional solver guarantee của SATLM và reference-equivalence của Beyond Solver Verdicts, không phải bảo đảm mới từ các paper. [SATLM](https://arxiv.org/abs/2305.09656), [Beyond Solver Verdicts](https://arxiv.org/html/2609.11085v1).
- GenV là hướng huấn luyện riêng khi đã có tập NL–IR tham chiếu tốt; chưa phải giải pháp cắm vào TokenLab hiện tại. Điểm áp dụng ngay là bộ negative controls có cùng verdict nhưng khác nghĩa, và đo false acceptance của audit. [Beyond Solver Verdicts, §4](https://arxiv.org/html/2609.11085v1).

### Gaps

- Không nguồn nào ở đây đo tỷ lệ giảm UNKNOWN trên scoped IR, Python CFG, PRE/POST hoặc tập 250 CoT của repo. Không thể lấy điểm task-level của SATLM hay AUROC của GenV làm dự báo F1 cho repo. [Phạm vi SATLM](https://arxiv.org/abs/2305.09656), [phạm vi GenV](https://arxiv.org/html/2609.11085v1).

## Sửa bản dịch bằng semantic feedback như thế nào

### Takeaway

Hai cơ chế đáng mượn: giữ/bỏ repair theo nghĩa gốc thay vì chỉ theo cú pháp, và roundtrip với chẩn đoán đúng tầng. Chúng bổ sung kiểm tra fidelity, không thay thế grammar/type/grounding xác định. [Logic-LM++](https://arxiv.org/html/2407.02514v2), [Roundtrip](https://arxiv.org/html/2604.25031v3).

### Cited Findings

- **LOGIC-LM++: Multi-Step Refinement for Symbolic Formulations**, Kirtania, Gupta, Radhakrishna, NLRSE workshop tại ACL 2024. Paper chỉ ra repair có thể chữa lỗi syntax nhưng đổi “No young person teaches” thành “all young people teach”. Phương pháp thêm pairwise evaluation giữa formulation cũ/mới theo NL và backtracking để loại cập nhật không cải thiện alignment. Đây vẫn là LLM judge, không phải oracle ngữ nghĩa. Bài toán đánh giá là FOLIO/ProofWriter/AR-LSAT, không phải grounding các dòng Python. [Proceedings](https://aclanthology.org/2024.nlrse-1.6/), [full text §1, §3.2–3.3](https://arxiv.org/html/2407.02514v2).
- **Faithful Autoformalization via Roundtrip Verification and Repair**, Amrollahi, Lopez, Barrett, arXiv preprint 2604.25031v3, 21-09-2026. Pipeline NL→F1→NL′→F2, formal equivalence F1≡F2, rồi stage-level diagnosis và repair tầng bị lỗi; sửa tầng trước phải xây lại artifact downstream. V3 đánh giá hai miền luật Texas và hai model. Tác giả nói agreement cần nhưng chưa đủ: các tầng có thể cùng mắc một lỗi. Hiệu quả scoped repair phụ thuộc độ tin cậy của diagnoser; thay diagnoser đã cải thiện kết quả. Không dùng con số abstract v1 như kết quả v3. [Primary v3, §3–4, §7.5 và limitations](https://arxiv.org/html/2604.25031v3).

### Inferences

- Có thể thực hiện trên từng clause đã có source span và program-point ID: IR→canonical NL bằng renderer xác định; translator độc lập đọc canonical NL để tạo IR thứ hai; compiler kiểm tương đương sau khi căn chỉnh symbol/type/domain/point/phase. Khi fail, chỉ sửa field/tầng có diagnostic. Đây là adaptation từ roundtrip, không được paper chứng minh riêng cho Python. [Roundtrip](https://arxiv.org/html/2604.25031v3).
- Không nhét đầy đủ code invariants vào phép kiểm fidelity: hai predicate khác nghĩa nhưng đều được code bảo đảm có thể trở thành tương đương trên các reachable states. Fidelity nên kiểm nội dung claim trên không gian trạng thái có kiểu/phạm vi đã căn chỉnh; code verification là bước riêng. Đây là suy luận logic từ việc tách reference-equivalence và source intent. [Beyond Solver Verdicts, §3 và Appendix B](https://arxiv.org/html/2609.11085v1).
- Pairwise backtracking có ích để tránh sửa cú pháp làm mất phủ định/antecedent/PRE–POST. Nhưng nếu chỉ giảm UNKNOWN bằng cách bỏ gate hoặc chấp nhận mọi repair, có thể tăng silent wrong translations. Nên đo fidelity false acceptance song song decision coverage. [Logic-LM++](https://arxiv.org/html/2407.02514v2), [Roundtrip](https://arxiv.org/html/2604.25031v3).

### Gaps

- Paper roundtrip là preprint; chưa xác minh venue accepted. Không có bảo đảm rằng F1≡F2 suy ra F1 đúng nghĩa NL, và NLI auxiliary cũng không tạo chứng minh đó. [Tác giả nêu giới hạn ở §3 và limitations](https://arxiv.org/html/2604.25031v3).
- Không paper nào cung cấp ngay cơ chế chuyển nguyên CoT dài thành nhiều bundle giữ đủ mọi factual clause, hay giải quyết giới hạn 12 obligations. Cần tự xây coverage ledger và đánh giá cùng unit/cohort/budget. Đây là khoảng trống so với các phạm vi mô tả trong [Logic-LM++](https://arxiv.org/html/2407.02514v2) và [Roundtrip](https://arxiv.org/html/2604.25031v3).

## Làm sao bảo đảm không biến CoT sai thành đúng

### Takeaway

Không được đánh giá translator chỉ trên các input đúng hoặc theo tỷ lệ provable/VERIFIED. Một công trình mới sát chính xác vấn đề này là FaithformBench: formalizer có thể âm thầm sửa input sai, kể cả bằng đổi type để tạo tiền đề mâu thuẫn. [FaithformBench](https://arxiv.org/pdf/2608.10916).

### Cited Findings

- **FaithformBench: Benchmarking Faithfulness of Mathematical Chain-of-Thought Autoformalisation**, Cornish và cộng sự, arXiv preprint 2608.10916v1, 11-08-2026. Tạo perturbations của reasoning steps để kiểm cả validity preservation và invalidity preservation. Tác giả đánh giá tám formalizer trên bốn tập toán và quan sát silent correction. Ví dụ input có x∈R và 3^x=5; formalizer đổi x thành N, khiến tiền đề vô nghiệm và chứng minh kết luận sai bằng ex falso. Phương pháp chỉ phát hiện/lập cận dưới cho một số lỗi; cùng truth value không đủ để chứng minh fidelity, và semantic drift có thể lọt. Không phải mọi lần prover không tìm ra proof đều là statement false. [Primary PDF §1, §3–4](https://arxiv.org/pdf/2608.10916), [official artifact](https://github.com/Ighina/FaithformBench).

### Inferences

- Nên tạo một tập kiểm thử fidelity phụ, tách khỏi CoT benchmark bất biến: đảo dấu, bỏ guard, đổi PRE→POST, thay FIRST→ALL, đổi type/domain, thay conjunction bằng một conjunct, và gán predicate hằng. Mỗi cặp có NL và formal reference/negative được kiểm độc lập. Mục tiêu là kiểm translator có giữ sai lầm và audit có phát hiện drift; không thay CoT gốc và không dùng SMT verdict để “sửa” nội dung gốc. Đây là adaptation từ perturbation methodology, không phải kết quả đã chạy. [FaithformBench](https://arxiv.org/pdf/2608.10916).
- Hai chỉ số cần tách: (a) tỷ lệ tạo được bản dịch có kiểu/grounded và (b) tỷ lệ bản dịch được nhận nhưng sai nghĩa. Tăng (a) bằng giảm gate mà làm xấu (b) không phải cải thiện verifier. Bộ kiểm chứng SMT chỉ nên nhận IR sau các gate fidelity; UNKNOWN còn lại phải giữ nguyên nếu không đủ căn cứ dịch. [FaithformBench](https://arxiv.org/pdf/2608.10916), [SATLM](https://arxiv.org/abs/2305.09656).

### Gaps

- FaithformBench dùng Lean/toán và step-wise assessment; không xử lý CodeTest/CodeAssert speech acts, Python CFG, multiple visits hay PRE/POST. Những phần đó vẫn là đóng góp/thiết kế riêng cần chứng minh bằng kiểm thử của repo. Các negative controls chỉ phát hiện một số lỗi; pass không có nghĩa translator hết lỗi. [FaithformBench §3 và limitations](https://arxiv.org/pdf/2608.10916).

### Replacement shortlist theo yêu cầu mới

Bảng này là các **front-end thay thế module CoT→SMT hiện tại**, không phải thêm các vá nhỏ lên typed IR đang dùng. Adapter Python/program-point là phần repo vẫn phải tự viết; chưa paper nào cung cấp module drop-in cho source và CoT này.

| Phương pháp thay thế | I/O module khả thi | Artifact đã xác minh | Phù hợp và trở ngại |
|---|---|---|---|
| **Logic-LM formalizer + Logic-LM++ semantic backtracking** | Input NL nguyên văn và vocabulary; sinh formulation theo ngôn ngữ solver, parser diagnostics→refiner, judge so cặp bản cũ/mới theo NL; output formula được chấp nhận hoặc abstain. Với repo, chọn SMT-LIB thay custom typed-obligation DSL, kèm binding/point metadata tối thiểu. | [Logic-LM official](https://github.com/teacherpeterpan/Logic-LLM) có code formalization/refinement; chưa xác minh được official implementation riêng của ++. | Kiến trúc thay front-end thực sự; ++ ngăn sửa cú pháp làm đổi nghĩa. Cần tự thêm source-state grounding; bộ judge vẫn có lỗi. Không repair theo VERIFIED. [Paper ++](https://arxiv.org/html/2407.02514v2) |
| **SatLM direct declarative formalization** | NL/code context→declarative constraints + Boolean claim SMT-LIB→Z3. Không đi qua grammar obligation hiện tại. | [SatLM official](https://github.com/xiye17/SAT-LM). | Đối chứng triển khai nhanh, nhưng repo **đã có Baseline A thuộc hướng này**. Không gọi đây là phương pháp mới/chắc chắn cải thiện. Loop summary/code semantics do LLM dịch có thể sai. [Paper](https://arxiv.org/abs/2305.09656) |
| **Roundtrip autoformalizer thay thế** | NL→SMT F1→NL′→SMT F2; kiểm F1 XOR F2, diagnose/repair tầng lỗi trong budget; output F1 + certificate agreement + abstention status. | [Official Python/Z3 artifact](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization), README xác nhận pipeline SMT-LIB trực tiếp. | Phù hợp nhất để thử front-end mới có fidelity checking và vẫn SMT cuối. Cần schema Python/program states thay schema luật. Code công khai dùng OpenAI/Anthropic client; adapter TokenLab chưa được xác minh. Agreement không bảo đảm giữ nghĩa NL. [Paper v3](https://arxiv.org/html/2604.25031v3) |
| **N-best direct formalization + faithfulness-trained reranker** | Generate nhiều SMT candidates; learned scorer đọc (NL,candidate) chọn bản tương đương ý gốc, rồi Z3 kiểm code. Không chọn theo tỷ lệ VERIFIED. | [GenV paper](https://arxiv.org/html/2609.11085v1); chưa xác minh public weights/code chính thức. | Hướng trung hạn thay heuristic audit bằng learned fidelity model. Cần formal reference và hard negatives để huấn luyện; score không phải proof và không trực tiếp chữa compile UNKNOWN. |

Đề nghị so **Roundtrip front-end** với **Logic-LM++-style formalizer/refiner** và **Baseline A direct** trên cùng tập CoT/đơn vị chấm, cùng budget. Đừng đưa toàn CoT vào một custom Bundle 12 nghĩa vụ: front-end mới phải trả danh sách formulas gắn với toàn bộ spans, hoặc abstain có lý do; mọi nghĩa vụ được tổng hợp sau khi SMT chấm. Đây là thiết kế thí nghiệm mới, chưa có kết quả thực nghiệm.

Hợp đồng đầu ra tối thiểu đề nghị cho mọi replacement: `[{span_id, formula_smtlib, declared_symbols, source_state_binding, modality, translation_status}]`. `source_state_binding` vẫn cần vì ngay cả SMT chuẩn cũng không tự biết một biến là PRE, POST hay lần lặp nào. Translator chỉ được đọc CoT/code, không được đọc nhãn; phải giữ cả false claims. FaithformBench là **bộ đánh giá fidelity**, không phải replacement translator. [FaithformBench](https://arxiv.org/pdf/2608.10916)
