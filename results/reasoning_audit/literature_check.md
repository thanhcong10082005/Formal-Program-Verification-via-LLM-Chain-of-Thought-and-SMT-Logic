# Kiểm tra tài liệu: khoảng trống "chấm từng bước suy luận về chương trình"

Ngày kiểm tra: 2026-12-04.

Phạm vi đọc: chủ yếu là trang abstract (arXiv / ACL Anthology), Một số nhận định được đối chiếu thêm với phần phương pháp hoặc phụ lục trong bản HTML. Đây là khảo sát nhanh. Trước khi đưa số liệu hoặc nhận định chi tiết vào báo cáo, cần mở PDF và đối chiếu lại.

## 1. Phán quyết

Claim được kiểm tra: *"Existing benchmarks for LLM reasoning about programs mostly score only the final answer (output/verdict); they do not formally check each intermediate reasoning step."*

**Phán quyết: YẾU. Với cách viết hiện tại thì không bảo vệ được. Chỉ một phiên bản hẹp hơn nhiều còn đứng vững.**

| Vế của claim | Đánh giá | Lý do |
|---|---|---|
| "benchmark mostly score only the final answer" | Yếu, đã lỗi thời nếu viết không kèm điều kiện | CRUXEval đúng là chấm dự đoán input/output. Nhưng REval, CES, CodeSense, CoRE đã chấm trạng thái / hành vi trung gian. StepCodeReasoner và ExecVerify còn thưởng RL theo từng bước đối chiếu với execution. CoRE và CodeSense cũng tự nêu rằng phần lớn benchmark *trước đó* chỉ chấm đầu ra, nên chỉ có thể viết "nhiều benchmark phổ biến". |
| "do not formally check each intermediate reasoning step" | Sai nếu hiểu là phát biểu phổ quát | *Assessing LLM Program Reasoning through Equivalence Proofs* (arXiv 2611.36678, 26/11/2026) kiểm tra từng claim trung gian trong chứng minh về chương trình bằng SMT (cvc5), có trạng thái valid / invalid (có phản ví dụ) / unresolved. [Phụ lục B](https://arxiv.org/html/2611.36678v1) xác nhận họ chạy lại phản ví dụ bằng trình thông dịch tham chiếu với số nguyên không giới hạn, nên replay phản ví dụ cũng đã có tiền lệ. *Towards Verified Code Reasoning by LLMs* (arXiv 2509.26546) trích fact từ lời giải thích của agent rồi kiểm tra hình thức bằng Datalog (Soufflé). |
| Hiện tượng "right verdict, wrong reasoning" | Không mới | CES loại các trường hợp "output đúng nhưng bước trung gian sai". CoRE gọi là "superficial execution". VERA (arXiv 2610.06366) có tiêu đề đúng là "Correct Verdicts, Flawed Reasoning". |

Phần **chưa tìm thấy** công trình nào làm (trong phạm vi tìm kiếm này, không phải bằng chứng là không tồn tại): kết hợp đồng thời (a) các khẳng định trung gian do LLM tự chọn và xuất dưới dạng JSON (dòng và biểu thức), không theo một khung chứng minh định sẵn, (b) về chương trình **Python**, (c) mỗi claim được neo vào nút AST và kiểm tra bằng **SMT/Z3 trên miền input** thay vì chỉ một lần chạy, (d) nhãn nhiều giá trị, trong đó counterexample đi kèm **input chạy lại được**.

## 2. Các công trình gần nhất

Cột "Hình thức?" nghĩa là: bước được phán quyết bởi solver / verifier (SMT, logic), khác với so khớp execution hoặc LLM judge.

| Công trình | Kiểm tra gì ở mỗi bước | Hình thức? | Chương trình? | Khác với đề tài (dự kiến) |
|---|---|---|---|---|
| *Assessing LLM Program Reasoning through Equivalence Proofs* (2611.36678) | Từng judgment / luật trong proof skeleton Relational Hoare Logic, và cách ghép chúng; bước chưa chứng minh được để thành assumption | Có: checker luật + cvc5; bit-vector, unroll vòng lặp có chặn | Có: 200 cặp chương trình tương đương, hai ngôn ngữ mệnh lệnh nhỏ với cú pháp lạ | Dùng JSON theo khung chứng minh cho bài toán tương đương trong hai ngôn ngữ mệnh lệnh. Phản ví dụ được chạy lại bằng trình thông dịch tham chiếu. |
| *Towards Verified Code Reasoning by LLMs* (2509.26546) | LLM trích predicate từ lời giải thích; Soufflé kiểm tra điều kiện xác minh | Có (Datalog), không dùng Z3 | Có: ví dụ C/C++; 20 lỗi uninitialized + 20 truy vấn equivalence | Nhãn cho cả câu trả lời, không cho từng bước; không thấy mô tả input phản ví dụ; quy mô nhỏ |
| *Correct Verdicts, Flawed Reasoning* (VERA, 2610.06366) | Structured Reasoning Record kiểm tra theo 8 failure mode | Một phần: kiểm tra tất định dựa trên Tree-sitter AST + LLM judge; không SMT | Có: lỗ hổng C/C++ | Cũng neo AST và cũng nghiên cứu "verdict đúng, lý luận lỗi". Ép định dạng; không phản ví dụ; không chứng minh ngữ nghĩa |
| *Assessing Coherency and Consistency of Code Execution Reasoning* (CES, 2510.15079) | Giá trị biến, predicate, nhánh trong mô phỏng thực thi; luật coherence; output đúng mà bước sai bị coi là incoherent | Không (so với execution thật + luật) | Có: Python (HumanEval) | Định dạng điền chỗ trống; chỉ trên input cụ thể |
| *StepCodeReasoner* (2605.11922) | Giá trị tại các print-anchor, so khớp tuyệt đối với interpreter | Không (execution) | Có: Python | Khối reasoning tự do **không** được kiểm tra (theo phần đã đọc) |
| *ExecVerify* (2603.11226) | Next-statement, giá trị / kiểu biến | Không (execution trace) | Có | Mục tiêu là huấn luyện RL, không phải audit claim tự do |
| REval, *Reasoning Runtime Behavior of a Program with LLM* (2403.16437) | Hành vi runtime trung gian và tính nhất quán | Không (execution) | Có | Câu hỏi cố định, không phải claim do model tự viết trong CoT |
| CodeSense (2506.00750) | Giá trị và thuộc tính trung gian ở mức statement / block / function | Không (execution trace từ test) | Có: Python, C, Java | Như trên |
| CoRE (ACL Findings 2026) | Thăm dò trạng thái trung gian và tính bất biến theo cách cài đặt | Không thấy nêu (chỉ đọc abstract) | Có | Probe cố định, không audit CoT bằng solver |
| *Beyond Output Correctness* (CodeRQ-Bench, 2604.12379) | Độ đúng của cả chuỗi reasoning; nhãn do 3 chuyên gia; evaluator VERA (trùng tên, khác bài trên) | Không (LLM judge + search) | Có: tác vụ coding | Không nhãn từng bước (theo phần đã đọc), không solver |
| *Demystifying Errors in LLM Reasoning Traces* (2512.00215) | Gán nhãn tay bước sai đầu tiên | Không | Có: Python | Chỉ phân tích ca output sai |
| *Generating Verifiable Chain of Thoughts from Exection-Traces* (2512.00127; đã có trong bib: `thakur2026think`) | Thực thể trong từng câu CoT đối chiếu với trace | Không (LLM trích + so khớp) | Có: Python | Lọc dữ liệu huấn luyện, không chấm CoT của model được đánh giá |
| VCoT-Bench (2603.18334, ICML 2026) | Hoàn thành các bước chứng minh Verus bị che | Có (nền là verifier / solver; chỉ đọc abstract) | Có: Rust | Bài toán điền proof, không audit CoT tự do |
| HoarePrompt (2503.19599; bib: `bouras2026hoareprompt`) | LLM mô tả trạng thái tại các điểm chương trình | Không (ngôn ngữ tự nhiên) | Có | Sinh claim kiểu Hoare nhưng không kiểm chứng từng claim bằng solver (theo abstract) |
| *When is LLM-Based Program Reasoning Correct?* (2607.12490) | Dựng witness thực thi được để đỡ một suy luận trên code không đầy đủ | Một phần (witness) | Có | Cấp kết luận / bug report, không từng bước |
| FoVer / Kamoi et al. (2505.15960) | Nhãn lỗi từng bước từ Z3 và Isabelle để huấn luyện PRM | Có | Không (logic, theorem proving) | Ý tưởng "solver gán nhãn bước" đã có |
| FoVer / Pei et al. (TACL 2025) | Dịch reasoning sang FOL, kiểm bằng Z3 | Có | Không | Như trên |
| NSF-CoT (ACL Findings 2026) | Mỗi bước: SMT + LLM entailment | Có (lai) | Không (QA) | Như trên |
| VeriCoT (2511.04662) | Mỗi bước dịch sang FOL, kiểm logic | Có (lai) | Không | Như trên |
| VERGE (2601.20055) | Atomic claim: SMT hoặc ensemble LLM | Có (lai) | Không thấy nêu code | Như trên |
| SAFE (ACL 2025; bib: `liu2025safe`) | Mỗi bước toán hình thức hoá trong Lean 4 | Có | Không (toán) | Như trên |
| Loopy (2311.07948), LaM4Inv (ASE 2024) | LLM đề xuất invariant / predicate, verifier lọc | Có | Có | Mục tiêu là chứng minh chương trình, không đo độ đúng của lý luận |
| ProcessBench, PRM800K | Nhãn bước do người gán | Không | Không (toán) | Tiền lệ đánh giá process-level |
| LLMDFA (NeurIPS 2024), AutoBug (OOPSLA 2025) | LLM phân tích theo tác vụ con / theo path; LLMDFA dùng prover kiểm tính khả thi của path | LLMDFA: một phần; AutoBug: LLM suy luận trên path constraint | Có | Là công cụ phân tích, không phải benchmark chấm CoT |

## 3. Cách viết khoảng trống nên dùng

### Phiên bản đề xuất

> Nhiều benchmark phổ biến về suy luận trên chương trình (ví dụ CRUXEval) chỉ chấm đáp án cuối. Các công trình gần đây đã chấm trạng thái trung gian, chủ yếu bằng cách so với một lần thực thi cụ thể và theo định dạng định sẵn (REval, CES, CodeSense, StepCodeReasoner), hoặc kiểm tra hình thức lời giải thích đã được ép vào cấu trúc chứng minh, hoặc trên nhiệm vụ và ngôn ngữ khác (equivalence proofs với cvc5; Datalog trên fact trích từ lời giải thích của agent). Trong phạm vi khảo sát của chúng tôi (đến 12/2026), chúng tôi chưa thấy công trình nào lấy các khẳng định có cấu trúc do LLM tự chọn khi lý luận về chương trình **Python**, neo từng khẳng định vào AST, và dùng **SMT (Z3)** để gán cho mỗi claim một trong các nhãn verified / counterexample (kèm input chạy lại được) / unsupported / unknown / unreachable. Trên cơ sở đó, chúng tôi đo tỷ lệ và vị trí của các bước bị bác bỏ. Câu hỏi về phán quyết đúng nhưng lý luận sai cần dữ liệu cùng lượt sinh.

### Điều kiện để phát biểu trên đứng được

1. Không viết "first to formally check reasoning steps about programs" hay "first to study right verdict, wrong reasoning".
2. Báo cáo **coverage**: tỉ lệ claim được dịch sang SMT, tỉ lệ unsupported / unknown. Nếu coverage thấp, khác biệt với execution-based checking gần như mất.
3. Báo cáo **độ chính xác của bước dịch** claim sang công thức (mẫu có người gán nhãn). Solver chỉ bảo đảm cho công thức, không bảo đảm công thức khớp câu tiếng Anh.
4. Nêu rõ giới hạn ngữ nghĩa: tập con Python được mô hình hoá, chặn vòng lặp, kiểu số. "verified" phải ghi rõ là có chặn hay không.
5. Nên có **baseline so sánh**: (i) kiểm tra bằng execution / random testing cho cùng tập claim, để chứng minh Z3 bắt thêm được gì (claim lượng hoá trên mọi input, path hiếm); (ii) LLM-as-judge. Phản biện dễ gặp nhất là "chạy thử là đủ".
6. Replay mọi counterexample trên interpreter thật và báo cáo tỉ lệ tái hiện.

### Đóng góp nên nhấn mạnh

Điểm khác biệt nằm ở **tổ hợp** (khẳng định có cấu trúc do LLM tự chọn + Python + neo AST + SMT + phản ví dụ chạy lại được trên CPython + phân loại nhãn) và ở **số đo thực nghiệm**, không nằm ở từng ý riêng lẻ. Vì 2611.36678 mới xuất hiện 8 ngày trước ngày kiểm tra và hướng này đang đông, nên tìm lại ngay trước khi nộp.

## 4. BibTeX (chỉ các bài đã mở được trang hoặc xuất hiện trong kết quả tìm kiếm có URL)

Không lặp các key đã có trong `report/citations.bib` (`gu2024cruxeval`, `thakur2026think`, `bouras2026hoareprompt`, `liu2025safe`, `sun2024clover`, `wu2024lemur`, `zhong2026verytrace`, `ling2023deductive`, ...). Chú thích `% URL:` là nơi đã xác minh.

```bibtex
% URL: https://arxiv.org/abs/2611.36678
@article{wang2026equivproofs,
  author  = {Wang, Haozhi and Miltner, Anders and Chen, Jocelyn Qiaochu},
  title   = {Assessing {LLM} Program Reasoning through Equivalence Proofs},
  journal = {arXiv preprint arXiv:2611.36678},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2509.26546
@article{sistla2025verified,
  author  = {Sistla, Meghana and Balakrishnan, Gogul and Rondon, Pat and Cambronero, Jos{\'e} and Tufano, Michele and Chandra, Satish},
  title   = {Towards Verified Code Reasoning by {LLMs}},
  journal = {arXiv preprint arXiv:2509.26546},
  year    = {2025}
}

% URL: https://arxiv.org/abs/2610.06366
@article{hu2026correct,
  author  = {Hu, Boyue Caroline and Ahir, Kaivalya and Ni, Ronghao and Jia, Limin},
  title   = {Correct Verdicts, Flawed Reasoning: Structured Auditing of {LLM}-based Vulnerability Reasoning},
  journal = {arXiv preprint arXiv:2610.06366},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2510.15079
@article{liu2025coherency,
  author  = {Liu, Changshu and Chen, Yang and Jabbarvand, Reyhaneh},
  title   = {Assessing Coherency and Consistency of Code Execution Reasoning by Large Language Models},
  journal = {arXiv preprint arXiv:2510.15079},
  year    = {2025}
}

% URL: https://arxiv.org/abs/2402.09664
@article{liu2024codemind,
  author  = {Liu, Changshu and Chen, Yang and Jabbarvand, Reyhaneh},
  title   = {{CodeMind}: Evaluating Large Language Models for Code Reasoning},
  journal = {arXiv preprint arXiv:2402.09664},
  year    = {2024}
}

% URL: https://arxiv.org/abs/2403.16437
@inproceedings{chen2025reval,
  author    = {Chen, Junkai and Pan, Zhiyuan and Hu, Xing and Li, Zhenhao and Li, Ge and Xia, Xin},
  title     = {Reasoning Runtime Behavior of a Program with {LLM}: How Far Are We?},
  booktitle = {IEEE/ACM International Conference on Software Engineering (ICSE)},
  year      = {2025},
  note      = {arXiv:2403.16437}
}

% URL: https://arxiv.org/abs/2506.00750 ; https://iclr.cc/virtual/2026/poster/10008297 (trang ICLR chỉ thấy trong kết quả tìm kiếm)
@article{roy2025codesense,
  author  = {Roy, Monoshi Kumar and Chen, Simin and Steenhoek, Benjamin and Peng, Jinjun and Kaiser, Gail and Ray, Baishakhi and Le, Wei},
  title   = {{CodeSense}: a Real-World Benchmark and Dataset for Code Semantic Reasoning},
  journal = {arXiv preprint arXiv:2506.00750},
  year    = {2025}
}

% URL: https://aclanthology.org/2026.findings-acl.460/
@inproceedings{gao2026core,
  author    = {Gao, Jun and Peng, Yun and Qiao, Qian and Zhou, Changhai and Zhou, Yuhua and Zhang, Shiyang and Weng, Shichao and Xing, Zhenchang and Ren, Xiaoxue},
  title     = {{CoRE}: A Fine-Grained Code Reasoning Benchmark Beyond Output Prediction},
  booktitle = {Findings of the Association for Computational Linguistics: ACL 2026},
  pages     = {9446--9459},
  year      = {2026}
}

% URL: https://arxiv.org/abs/2605.11922
@article{wang2026stepcodereasoner,
  author  = {Wang, Hao and Li, Rui and Sha, Lei and Zhang, Jie M.},
  title   = {{StepCodeReasoner}: Aligning Code Reasoning with Stepwise Execution Traces via Reinforcement Learning},
  journal = {arXiv preprint arXiv:2605.11922},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2603.11226
@article{tang2026execverify,
  author  = {Tang, Lingxiao and Ye, He and Chu, Zhaoyang and Ye, Muyang and Liu, Zhongxin and Ren, Xiaoxue and Bao, Lingfeng},
  title   = {{ExecVerify}: White-Box {RL} with Verifiable Stepwise Rewards for Code Execution Reasoning},
  journal = {arXiv preprint arXiv:2603.11226},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2512.00215
@article{abdollahi2025demystifying,
  author  = {Abdollahi, Mohammad and Tasnia, Khandaker Rifah and Saha, Soumit Kanti and Yang, Jinqiu and Wang, Song and Hemmati, Hadi},
  title   = {Demystifying Errors in {LLM} Reasoning Traces: An Empirical Study of Code Execution Simulation},
  journal = {arXiv preprint arXiv:2512.00215},
  year    = {2025}
}

% URL: https://arxiv.org/abs/2506.10343
@inproceedings{jung2025execution,
  author    = {Jung, Dongwon and Zhou, Wenxuan and Chen, Muhao},
  title     = {Code Execution as Grounded Supervision for {LLM} Reasoning},
  booktitle = {Conference on Empirical Methods in Natural Language Processing (EMNLP)},
  year      = {2025},
  note      = {arXiv:2506.10343}
}

% URL: https://arxiv.org/abs/2604.12379
@article{li2026beyond,
  author  = {Li, Yuangang and Chen, Justin Tian Jin and Yu, Ethan and Hong, David and Ahmed, Iftekhar},
  title   = {Beyond Output Correctness: Benchmarking and Evaluating Large Language Model Reasoning in Coding Tasks},
  journal = {arXiv preprint arXiv:2604.12379},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2603.18334
@inproceedings{xie2026vcotbench,
  author    = {Xie, Zichen and Wang, Wenxi},
  title     = {Can {LLMs} Reason Like Automated Theorem Provers for {Rust} Verification? {VCoT-Bench}: Evaluating via Verification Chain of Thought},
  booktitle = {International Conference on Machine Learning (ICML)},
  year      = {2026},
  note      = {arXiv:2603.18334}
}

% URL: https://arxiv.org/abs/2607.12490
@article{liu2026completion,
  author  = {Liu, Zhiyuan and Li, Yihe and Carlson, Trevor E. and Wang, Huiyan and Meng, Ruijie and Duck, Gregory J.},
  title   = {When is {LLM}-Based Program Reasoning Correct? {A} Completion Semantics for {LLM}-Based Code Inference},
  journal = {arXiv preprint arXiv:2607.12490},
  year    = {2026}
}

% URL: https://arxiv.org/abs/2505.15960
@inproceedings{kamoi2026fover,
  author    = {Kamoi, Ryo and Zhang, Yusen and Zhang, Nan and Das, Sarkar Snigdha Sarathi and Zhang, Ranran Haoran and Yin, Wenpeng and Zhang, Rui},
  title     = {Efficient {PRM} Training Data Synthesis via Formal Verification},
  booktitle = {Findings of the Association for Computational Linguistics: ACL 2026},
  year      = {2026},
  note      = {arXiv:2505.15960}
}

% URL: https://aclanthology.org/2025.tacl-1.61/
@article{pei2025fover,
  author  = {Pei, Yu and Du, Yongping and Jin, Xingnan},
  title   = {{FoVer}: First-Order Logic Verification for Natural Language Reasoning},
  journal = {Transactions of the Association for Computational Linguistics},
  volume  = {13},
  pages   = {1340--1359},
  year    = {2025}
}

% URL: https://aclanthology.org/2026.findings-acl.516/
@inproceedings{pramanik2026nsfcot,
  author    = {Pramanik, Vishal and Maliha, Maisha and Bastian, Nathaniel D. and Velasquez, Alvaro and Jha, Susmit and Jha, Sumit Kumar},
  title     = {{NSF-CoT}: Neuro-Symbolic Formal Verification of Chain-of-Thought Faithfulness in Contextual Question Answering},
  booktitle = {Findings of the Association for Computational Linguistics: ACL 2026},
  pages     = {10645--10663},
  year      = {2026}
}

% URL: https://arxiv.org/abs/2511.04662
@article{feng2025vericot,
  author  = {Feng, Yu and Weir, Nathaniel and Bostrom, Kaj and Bayless, Sam and Cassel, Darion and Chaudhary, Sapana and Kiesl-Reiter, Benjamin and Rangwala, Huzefa},
  title   = {{VeriCoT}: Neuro-symbolic Chain-of-Thought Validation via Logical Consistency Checks},
  journal = {arXiv preprint arXiv:2511.04662},
  year    = {2025}
}

% URL: https://arxiv.org/abs/2601.20055
@article{singh2026verge,
  author  = {Singh, Vikash and Cassel, Darion and Weir, Nathaniel and Feng, Nick and Bayless, Sam},
  title   = {{VERGE}: Formal Refinement and Guidance Engine for Verifiable {LLM} Reasoning},
  journal = {arXiv preprint arXiv:2601.20055},
  year    = {2026}
}

% URL: https://aclanthology.org/2025.acl-long.50/
@inproceedings{zheng2025processbench,
  author    = {Zheng, Chujie and Zhang, Zhenru and Zhang, Beichen and Lin, Runji and Lu, Keming and Yu, Bowen and Liu, Dayiheng and Zhou, Jingren and Lin, Junyang},
  title     = {{ProcessBench}: Identifying Process Errors in Mathematical Reasoning},
  booktitle = {Annual Meeting of the Association for Computational Linguistics (ACL)},
  pages     = {1009--1024},
  year      = {2025}
}

% URL: https://arxiv.org/abs/2305.20050
@article{lightman2023verify,
  author  = {Lightman, Hunter and Kosaraju, Vineet and Burda, Yura and Edwards, Harri and Baker, Bowen and Lee, Teddy and Leike, Jan and Schulman, John and Sutskever, Ilya and Cobbe, Karl},
  title   = {Let's Verify Step by Step},
  journal = {arXiv preprint arXiv:2305.20050},
  year    = {2023}
}

% URL: https://arxiv.org/abs/2311.07948
@article{kamath2023loopy,
  author  = {Kamath, Adharsh and Senthilnathan, Aditya and Chakraborty, Saikat and Deligiannis, Pantazis and Lahiri, Shuvendu K. and Lal, Akash and Rastogi, Aseem and Roy, Subhajit and Sharma, Rahul},
  title   = {Finding Inductive Loop Invariants using Large Language Models},
  journal = {arXiv preprint arXiv:2311.07948},
  year    = {2023}
}

% URL: https://conf.researchr.org/details/ase-2024/ase-2024-research/33/LLM-Meets-Bounded-Model-Checking-Neuro-symbolic-Loop-Invariant-Inference
@inproceedings{wu2024lam4inv,
  author    = {Wu, Guangyuan and Cao, Weining and Yao, Yuan and Wei, Hengfeng and Chen, Taolue and Ma, Xiaoxing},
  title     = {{LLM} Meets Bounded Model Checking: Neuro-symbolic Loop Invariant Inference},
  booktitle = {IEEE/ACM International Conference on Automated Software Engineering (ASE)},
  year      = {2024}
}

% URL: https://arxiv.org/abs/2402.10754
@inproceedings{wang2024llmdfa,
  author    = {Wang, Chengpeng and Zhang, Wuqi and Su, Zian and Xu, Xiangzhe and Xie, Xiaoheng and Zhang, Xiangyu},
  title     = {{LLMDFA}: Analyzing Dataflow in Code with Large Language Models},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  year      = {2024},
  note      = {arXiv:2402.10754}
}

% URL: https://arxiv.org/abs/2505.13452
@article{li2025autobug,
  author  = {Li, Yihe and Meng, Ruijie and Duck, Gregory J.},
  title   = {Large Language Model Powered Symbolic Execution},
  journal = {Proceedings of the ACM on Programming Languages (OOPSLA)},
  year    = {2025},
  note    = {arXiv:2505.13452}
}
```

## 5. Những điều chưa xác minh được

- **2611.36678:** chỉ đọc tóm tắt và một phần HTML qua công cụ tóm tắt (khoảng 200k/218k ký tự, theo hai lượt hỏi). Cần tự đọc: CoT tự do có được kiểm tra từng bước ở đâu không; định dạng phản ví dụ; con số "377 task verdict đúng nhưng không có proof được chấp nhận"; phần limitations.
- **2509.26546, VERA 2610.06366, CES, 2512.00127, 2604.12379, StepCodeReasoner:** bản HTML chỉ được đọc một phần.
- **VERA 2610.06366:** con số "khoảng 60% verdict đúng kèm claim bịa / không kiểm chứng được" và "bắt được 87% lỗi LLM judge bỏ sót" lấy từ tóm tắt abstract, chưa đối chiếu bảng.
- **CoRE:** tải PDF thất bại; chỉ đọc abstract, nên chưa biết chính xác cách đo process transparency.
- **VCoT-Bench:** chưa xác minh cách chấm completion (có chạy lại Verus hay không).
- **Lemur, Code2Inv, Clover (bản ICLR), SAFE, HoarePrompt:** không xác minh lại venue trong `citations.bib`. Trang arXiv của HoarePrompt và Clover không ghi venue, trong khi bib ghi ICSE 2026 và ICLR 2024: nên kiểm tra bằng nguồn của nhà xuất bản. Không tìm / mở trang riêng của Lemur và Code2Inv.
- **REFUTE (Sinha et al., 2025), CodePRM, GenPRM:** chỉ thấy được nhắc trong bài khác hoặc trong snippet; chưa mở, không đưa BibTeX.
- Các bài chỉ thấy qua snippet và chưa đánh giá: *Teaching LLMs Program Semantics via Symbolic Execution Traces* (đã đọc abstract: dùng trace để huấn luyện, không audit từng bước), *SymDiag* (arXiv 2608.08786, chưa mở), *Solver to System* (arXiv 2611.21964, chưa mở).
- Việc "không tìm thấy" tổ hợp CoT tự do + Python + AST + Z3 theo từng claim chỉ dựa trên tìm kiếm web trong một phiên. Chưa rà soát có hệ thống OpenReview, DBLP, danh sách trích dẫn ngược, hay bài chưa được index.
