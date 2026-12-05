# NL sang SMT bằng IR có kiểu và giải mã có ràng buộc

## Có thể dùng IR và grammar để giảm lỗi hình thức hóa nào?

### Takeaway

Paper gần nhất về tên bài toán là **NL2SMT (2026)**: tách NL → IR rõ cấu trúc → SMT-LIB. Với triển khai hiện tại dùng API chat, hướng khả thi trước mắt là mượn sự phân tách này để sinh IR có kiểu và compile cục bộ; không cần sinh lại CoT hoặc chạy lại solver với timeout lớn hơn. Phần grammar/type-constrained decoding là công cụ hỗ trợ tính hợp lệ của đầu ra, không phải chứng minh bản dịch đúng ý CoT.

### Cited Findings

**1. NL2SMT — A LLM based SMT-LIB generation framework.** Zhiyuan Miao, JianQi Shi, Yanhong Huang, Xin Guo; *Information and Software Technology* 198, article108229, October2026; DOI `10.1016/j.infsof.2026.108229`. Publisher abstract/intro mô tả hai bước: syntax-aware prompting tạo IR giữ NL làm lõi nhưng làm cấu trúc logic tường minh, sau đó model fine-tuned chuyển IR thành SMT assertion. Dữ liệu gồm trên5000 cặp NL–SMT sinh từ SMT-LIB; giới hạn được tác giả nêu là chủ yếu single-theory và NL sinh từ benchmark chưa bao phủ sự đa dạng NL thực tế. Chỉ xác minh được **publisher abstract, introduction và section previews**, chưa truy cập được toàn văn để kiểm tra schema IR hoặc evaluation protocol chi tiết. [Publisher](https://www.sciencedirect.com/science/article/pii/S0950584926002181), [section previews](https://www.sciencedirect.com/science/article/abs/pii/S0950584926002181).

**2. Synchromesh: Reliable Code Generation from Pre-trained Language Models.** Gabriel Poesia, Oleksandr Polozov, Vu Le, Ashish Tiwari, Gustavo Soares, Christopher Meek, Sumit Gulwani; **ICLR2022**. Đã đọc toàn văn HTML, nhất là §3 và AppendixF. Constrained Semantic Decoding dùng completion engine để giới hạn continuation theo syntax và các constraint scope/type/context được mã hóa; phần TST truy hồi ví dụ là thành phần khác. Các thí nghiệm gốc là SQL, Vega-Lite và SMCalFlow, không phải program-grounded CoT→SMT. AppendixF nói biến thể dùng API công khai vẫn cần bias trên logits; do đó không mặc định chạy được bằng endpoint chat chỉ trả text. [Paper full text](https://arxiv.org/html/2201.11227v1), [trang tác giả/venue](https://www.microsoft.com/en-us/research/publication/synchromesh-reliable-code-generation-from-pre-trained-language-models/).

**3. Grammar Prompting for Domain-Specific Language Generation with Large Language Models.** Bailin Wang, Zi Wang, Xuezhi Wang, Yuan Cao, RifA.Saurous, Yoon Kim; **NeurIPS2023**. Đã đọc full HTML §3.1–3.2/Algorithm1. Mỗi demonstration có grammar BNF chuyên biệt là tập con của grammar DSL; lúc inference model dự đoán grammar rồi output. Thuật toán thử decode cả continuation, Earley parser tìm prefix hợp lệ và terminal có thể nối, rồi dùng xác suất model để chọn terminal trước khi tiếp tục. Paper đánh giá DSL semantic parsing, PDDL và SMILES; không xác nhận grounding PRE/POST. [Proceedings](https://proceedings.neurips.cc/paper_files/paper/2023/hash/cd40d0d65bfebb894ccc9ea822b47fa8-Abstract-Conference.html), [method full text](https://arxiv.org/html/2305.19234v3#S3).

**4. PICARD: Parsing Incrementally for Constrained Auto-Regressive Decoding from Language Models.** Torsten Scholak, Nathan Schucher, Dzmitry Bahdanau; **EMNLP2021**, pp9895–9901. Reject token không hợp lệ bằng incremental parser trong decoding; đánh giá text-to-SQL Spider/CoSQL. Implementation tích hợp vào top-k/beam search và parser AST SQL. Đây là nền tảng cho cú pháp/schema checking, không phải một NL→SMT system. [Proceedings/paper](https://aclanthology.org/2021.emnlp-main.779/), [official implementation](https://github.com/ServiceNow/picard).

**5. Type-Constrained Code Generation with Language Models.** Niels Mündler, Jingxuan He, Hao Wang, Koushik Sen, Dawn Song, Martin Vechev; **PACMPL9, PLDI, Article171, June2025**; DOI `10.1145/3729274`. Dùng prefix automata, type inference và tìm inhabitable types để bảo đảm prefix có thể hoàn tất thành chương trình well-typed. Lý thuyết trên simply-typed language, prototype TypeScript; thí nghiệm synthesis/translation/repair không phải claim extraction. [Paper](https://arxiv.org/abs/2504.09246), [DOI/full publisher text](https://doi.org/10.1145/3729274).

### Inferences

- **Đề xuất áp dụng:** ưu tiên IR dạng tree thay vì Python expression string tự do: `Implies(antecedent, consequent)`, `Compare(op,lhs,rhs)`, `Not(guard)`, `Max(args)`, cùng `kind`, `phase`, `visit_scope`, `source_span`, `anchor`, `input_domain`. Sau validation, compiler cục bộ xuất Python AST hoặc Z3 AST. Đây là thiết kế cho repo, **không phải schema nguyên bản đã xác minh của NL2SMT**.
- Grammar của IR chỉ cho phép Boolean implication bằng node `Implies`; không có token tự do `implies` hay `=>`. Validator phân biệt BoolExpr và IntExpr; phép `is False` chỉ được hạ thành `Not` khi operand thật sự có kiểu Bool. Compiler hạ max/min nhiều đối số thành call hai đối số theo khả năng backend.
- Đây trực tiếp nhắm 15 lỗi syntax, 1 identity ngoài subset và giới hạn max arity đã thấy trong thử nghiệm offline. **Không đồng nghĩa cả15 trường hợp sẽ thành VERIFIED**: trong số đó có `return` và quan hệ old/new chưa biểu diễn được bằng STATE; một số còn sai timing.
- Với `STATE`, validator có thể từ chối tên chưa có trong environment tại `(anchor,phase)` trước khi hỏi LLM audit. Với `UNREACHABLE`, bắt buộc provenance của assertion về statement không chạy, không chỉ provenance rằng guard sai. Những constraint đó cần kiến thức program-state của repo; grammar tổng quát không tự có.

### Gaps

- Không tìm được primary preprint hoặc official code/data của NL2SMT qua các truy vấn title/author/GitHub/arXiv. Không được viết paper này đã có artifact runnable, hoặc đã đọc toàn văn. Publisher previews đủ để xác nhận ý tưởng hai bước, không đủ để tái lập.
- Chưa có bằng chứng các công trình trên tự động giải quyết 21 lỗi timing, 7 câu “code kiểm tra” hoặc 3 transition của cohort. Không ngoại suy số accuracy của benchmark paper thành mức giảm UNKNOWN ở repo.

## Artifact nào dùng được và chi phí tích hợp với TokenLab là gì?

### Takeaway

Grammar Prompting và NL2SMT hữu ích nhất cho thiết kế pipeline black-box; PICARD/Synchromesh/type-constrained decoding có yêu cầu truy cập generation internals hoặc API scoring/bias mà endpoint hiện tại chưa được xác nhận hỗ trợ. Do đó nên bắt đầu bằng IR nhỏ + validator/compiler + retry ở cấp bản dịch, thay vì tuyên bố có thể cắm token masking vào TokenLab.

### Cited Findings

- **Grammar Prompting official code** có `neural_lark` cho prompting/constrained generation và `minEarley` cho Earley parsing. README nêu các API GPT/Azure/Google đời cũ được dùng trong script. Tuy vậy Algorithm1§3.2 còn cần xác suất model để xếp hạng các terminal nhiều token; API-only trong bài không có nghĩa chỉ cần một chat endpoint bất kỳ. [Official code](https://github.com/berlino/grammar-prompting), [Algorithm1/§3.2](https://arxiv.org/html/2305.19234v3#S3.SS2).
- **PICARD official code** tại ServiceNow là bản implementation của tác giả, dùng attoparsec incremental parser và beam search; token top-k phải được kiểm tra trong vòng decode. [Official repository overview](https://github.com/ServiceNow/picard#how-does-picard-work).
- **Type-constrained generation official artifact** có code, reproduction scripts và test; phần sampler dùng `transformers`, implementation hiện chỉ TypeScript. Có thể dùng parser riêng mà không cài torch/flash-attention, nhưng port sang IR/SMT khác vẫn là việc phải làm. [Official artifact README](https://github.com/eth-sri/type-constrained-code-generation).
- **Synchromesh**: trang Microsoft và full paper đã xác minh; repo `kanishkg/synchromesh` tự mô tả là **unofficial reimplementation**, nên không được gọi nó là mã tác giả hoặc kết quả tái lập chính thức. AppendixF của paper yêu cầu `logit_bias` cho cơ chế API correction. [Paper AppendixF](https://arxiv.org/html/2201.11227v1#A6), [repo với tuyên bố unofficial](https://github.com/kanishkg/synchromesh).

### Inferences

- **Mức tích hợp thấp — nên làm trước:** `CoT immutable → source spans → typed JSON IR → local schema/type/scope checker → deterministic emitter`. Khi parser báo thiếu operand, type mismatch hoặc invalid anchor, chỉ gửi diagnostics và cùng source span về extractor để sinh lại **IR**, không sinh lại CoT. Mọi phiên bản lưu trace/hash. Đây là adaptation dựa trên decomposition/validity ideas, không phải tái lập nguyên trạng thuật toán paper.
- **Mức tích hợp trung bình:** cho extractor grammar BNF nhỏ và ví dụ specialization theo các loại claim; nếu output không parse được, dùng prefix/diagnostic-guided retry. Không hứa bảo đảm giải mã của Grammar Prompting khi chưa có terminal scoring như paper.
- **Mức tích hợp cao:** token-level PICARD/CSD/type-constrained generation khi tự host model hoặc xác minh server hỗ trợ grammar/logit control và xác suất terminal. Không nên đổi model/host ngay chỉ để sửa các lỗi free-form expression có thể loại bằng IR compiler.
- Vị trí gắn trong repo: thay output `expression: str` tự do ở `EXTRACTION_PROMPT`/`prepare_rows` trong `tools/run_narrative_cot_pilot.py`; thêm lowering trước `verify_claim`; scope environment lấy từ binding/CFG. `phase` và `visit_scope` cần được carry qua schema/binding chứ không chỉ ghi trong prose của audit.

### Gaps

- Chưa kiểm thử TokenLab có `logit_bias`, custom grammar, scoring multi-token continuations hay logprobs phù hợp. Tên “OpenAI-compatible” không đủ chứng minh các khả năng này.
- Artifact availability là bằng chứng có code, không phải bằng chứng đã chạy thành công trong môi trường repo. Không clone/install/train các artifact trong lượt nghiên cứu này.

## Cần giữ những hàng rào nào để UNKNOWN giảm mà nghĩa CoT không bị đổi?

### Takeaway

Các paper về constrained generation bảo đảm hoặc cải thiện **validity so với constraint được mã hóa**; chúng không chứng minh công thức giữ đúng nghĩa lời CoT. Phải giữ bước evidence/semantic fidelity độc lập và đánh giá lại trên cùng cohort, thay vì sửa claim theo counterexample cho đến khi solver trả VERIFIED.

### Cited Findings

- Synchromesh mô tả correctness của output theo constraint của completion engine; định nghĩa ngôn ngữ hợp lệ phụ thuộc vào CE do domain expert xây dựng. Paper không làm oracle ngữ nghĩa cho mọi diễn giải NL. [Full paper §3](https://arxiv.org/html/2201.11227v1#S3).
- PICARD official overview tách việc SQL valid khỏi việc phản ánh đúng câu hỏi NL; mục tiêu cú pháp không tự giải quyết nghĩa. [Official overview](https://github.com/ServiceNow/picard#about-picard).
- Grammar Prompting dùng grammar trung gian và parsing để ràng buộc DSL; đầu ra đúng grammar vẫn có thể chọn sai grammar/rule cho input. Việc áp dụng vào code-state grounding không nằm trong benchmark gốc của paper. [Paper §3–4](https://arxiv.org/html/2305.19234v3#S3).

### Inferences

- Thiết kế IR có `source_span` nguyên văn là cách giữ CoT làm evidence bất biến. `phase=POST` hoặc `Implies` chỉ thay bản hình thức hóa; không được thêm một fact từ code mà CoT không nói.
- Với câu “guard luôn false”, IR phải là `STATE(Not(guard))` ở dòng guard. Với câu “statement không chạy”, IR mới là `UNREACHABLE(statement)`. Hạn chế lựa chọn kind bằng evidence có thể giảm các lỗi dịch hai nghĩa, nhưng parser/type checker đơn thuần không đủ.
- Với `q` được tính ởL3, tách timing POST-L3 khỏi PRE-L3. Đừng dùng quy tắc `L+1` mù quáng: CFG successor có thể là điểm hợp nhánh hoặc loop header. Với guard có biến bị assignment sửa, antecedent phải dùng snapshot cũ; đây là việc của grounding/SSA, không phải khâu grammar.
- So sánh bản trước/sau theo source span cố định, số UNKNOWN ở mỗi gate và số translation fidelity errors; không chỉ Accuracy sau UNKNOWN→FALSE. Với nguồn CoT có fact sai, repair đúng phải giữ khả năng tạo COUNTEREXAMPLE, không tối ưu mọi bản dịch thành VERIFIED.
- Ưu tiên thực tế của riêng hướng này: **(A)** typed IR/compiler inspired by NL2SMT; **(B)** grammar/examples + parse-guided retry inspired by Grammar Prompting; **(C)** context-sensitive validator inspired by Synchromesh. PICARD và type-constrained generation là reference kỹ thuật cho giai đoạn có quyền điều khiển decoder.

### Gaps

- Không có paper nào trong nhóm này là giải pháp turnkey cho arbitrary frozen narrative CoT → Python PRE/POST/CFG-grounded SMT. Phần grounding và source-fidelity cần phối hợp với các paper/chứng cứ từ các nhóm nghiên cứu còn lại.
- Không có số liệu primary nào cho phép kết luận sẽ giảm UNKNOWN từ55 xuống một số xác định. Cần ablation trên cùng CoT/hash và cùng nhãn tham chiếu của repo.
