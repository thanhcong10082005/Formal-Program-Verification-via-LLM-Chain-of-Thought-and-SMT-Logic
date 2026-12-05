# Nút thắt thực nghiệm và kiểm tra fidelity

## NL sang IR có phải blocker lớn nhất của F1 hiện tại không

### Takeaway
Có, nếu phát biểu chính xác là **nút thắt quan sát được trong giao diện CoT → typed IR/grounding của lần chạy đã dừng**. Không đủ bằng chứng để nói SMT yếu, hoặc quy toàn bộ chênh lệch so với pilot72 cho chất lượng dịch NL: hai lần khác đơn vị chấm, tập mẫu, phân bố nhãn và mức tối ưu trên dữ liệu.

### Cited Findings
- Trạng thái dừng:225/500 verdicts đã được lưu, gồm107 Proposed và118 BaselineA. Đây chưa phải kết quả hoàn tất250 chương trình. Mỗi nguyên CoT được đưa vào một `__cot__` bundle. Nguồn: [stopped_run.json](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/stopped_run.json), [protocol.json](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/protocol.json), [runner](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/tools/run_benchmark250_methods.py).
- Trong107 mẫu Proposed đã hoàn tất, tham chiếu76TRUE/31FALSE; dự đoán thô4TRUE/3FALSE/100UNKNOWN. UNKNOWN→FALSE cho TP3,FP1,TN30,FN73; accuracy30.84%,recallTRUE3.95%,F1TRUE7.50%,MacroF126.14%. Đây là **tập con riêng của Proposed, không phải so sánh head-to-head**. Trong73FN,72 đến từUNKNOWN,1 từFALSE thô;28/30TN đến từUNKNOWN và chỉ2 từFALSE thô. Nguồn tính trực tiếp từ [results/](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/methods/proposed_scoped_ir/results), [reference.json](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/reference.json), với hàm [metrics](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/tools/score_narrative_baselines.py).
-100UNKNOWN đều trước SMT:93 IR/compiler/grounding/interface và7 upstream API/response. Nhóm theo diagnostic đầu tiên: evidence không nguyên văn21; vượt12obligations18; schema12; region11;end_line sai loại8;program point/phase7;upstream7;gate explicit unreachable4;speech-act gate3;input-scope gate2;compiler StopIteration2;unsupported exists_x1;undeclared/ambiguous res1;CONTROL fields sai loại1;missing transition snapshots1;and ít hơn2operand1. Các nhóm loại trừ nhau theo lỗi đầu tiên, không phải tất cả nguyên nhân tiềm ẩn. Nguồn: [results/](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/methods/proposed_scoped_ir/results), [compile_bundle](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/src/astverifier/core/scoped_ir.py), [prepare](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/tools/run_scoped_ir_pilot.py).
- Tập có cả hai phương pháp và thuộc235mẫu evaluation hiện có46 chương trình,31TRUE/15FALSE. Proposed:TP1,FP0,TN15,FN30;44UNKNOWN;F1TRUE6.25%,accuracy34.78%. BaselineA:TP12,FP1,TN14,FN19;15UNKNOWN;F1TRUE54.55%,accuracy56.52%. Đây vẫn chỉ là snapshot46paired, không ước lượng final235 chắc chắn. Nguồn: các [results](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/methods), [manifest](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/manifest.json).
- Pilot72 chấm các quote từ15CoT đã dùng phát triển, không nguyên CoT. Nhãn71TRUE/1FALSE; baseline alwaysTRUE đạt98.61%accuracy. README cũ ghi nhận ít nhất4bundleTRUE thiếu ý. Vì vậy F1TRUE89.92% không phải chứng nhận fidelity hoặc kết quả holdout. Nguồn: [pilot README](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/scoped_ir_cot_pilot_15_20261205/README.md).

### Inferences
-72/73FN=98.63% trong107mẫu riêngProposed là tác động trực tiếp của quy đổiUNKNOWN→FALSE. Thao tác ưu tiên là tăng faithful decision coverage trước SMT. Chỉ tăng timeoutZ3 không nhắm đúng các thất bại quan sát được.
- Không nên gọi toàn bộ93lỗi này là thất bại suy luận NL căn bản: nhiều lỗi là interface/serialization, lựa chọn ID/phase, giới hạnbundle, metadata tự do hoặc compiler không bắt exception. Có thể giảm bằng thiết kế giao diện trước khi thaymodel.
- Whole-CoT mộtbundle làm phức tạp đồng thời coverage, evidence,scope và grounding; nhưng chưa có ablation tách đóng góp từng yếu tố, nên đây là giả thuyết cơ chế có bằng chứng diagnostic chứ chưa là kết luận nhân quả hoàn chỉnh.

### Gaps
- Chưa chạy đủ250; không được trình bày225verdicts như250pairedprograms. Benchmark vẫn dừng, nghiên cứu này không gọiTokenLab.
- Chưa có human-gold cho toàn bộ250; reference là assistant semantic review. Số sai dịch lọt audit ngoài các mẫu đã rà chưa biết; giảmUNKNOWN không tự bảo đảm fidelity tăng.

## Paper nào giúp đánh giá đúng nghĩa thay vì chỉ solver pass

### Takeaway
Nên kiểm tra riêng **compiler/type correctness**, **NL–IR semantic fidelity**, và **program-vs-IR truth**. Không paper nào dưới đây cung cấp oracle không lỗi cho unrestricted English → SMT.

### Cited Findings
- **FormalAlign**, ICLR2025, JianqiaoLu etal.: học đồng thời sequence generation và representational alignment để chấm cặp informal/formal. Paper minh họa formal statement đượccompiler chấp nhận nhưng thiếu một biến và lệch ý; kiểm tra compiler hoặc độ giống bề mặt không phát hiện. Đây là learned evaluator, không phải chứng minh ngữ nghĩa. Primary: [ICLR paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/fceedf8c9c0ff51f41b9fe0294ef0070-Paper-Conference.pdf), sections1,3 vàAppendixK.
- **Autoformalize Mathematical Statements by Symbolic Equivalence and Semantic Consistency**, NeurIPS2024, ZenanLi etal.: tạo nhiều candidate, so sánh equivalence hình thức giữa chúng và back-translate để so với NL gốc. Có dùng ATP gồmZ3/CVC5/Sledgehammer. Paper cảnh báo embedding có thể không phân biệt thay đổi nhỏ nhưng quan trọng; human grounding vẫn cần. Áp dụng là chọn translation bằng fidelity, không chọn candidate vì làmCoT thànhTRUE. Primary: [NeurIPS paper](https://papers.nips.cc/paper_files/paper/2024/file/6034a661584af6c28fd97a6f23e56c0a-Paper-Conference.pdf), sections3.1–3.3 vàAppendixA.
- **Structure-Aware Equivalence for Evaluating Autoformalized Statements**, YiYu etal., arXivpreprintOct2026, chưa suy diễn là peer-reviewed: lập luận whole-statement logical equivalence quá thô cho fidelity và đề xuất quan hệ bảo toàn vai trò cấu trúc;ACE có thể trảEquivalent/Inequivalent/Inconclusive đối với formal candidate vàtrustedformalreference. Bài này hỗ trợ kiểm tra premise/conclusion/variable-role riêng; không trực tiếp giải quyếtNL–SMT khi không cóformalreference. Primary: [arXiv paper](https://arxiv.org/html/2610.25018v3), [metadata](https://arxiv.org/abs/2610.25018).

### Inferences
- Thiết kế audit cần giữ riêng antecedent, polarity,quantifier,input-domain,speechact vàPRE/POST. Với referenceIR tin cậy có thể dùngSMT kiểmXOR trên cùng variable mapping/domain, đồng thời kiểm tra role vànonvacuity. Không so toàn phát biểu đã đóng bằng equivalence đơn thuần rồi xem đó là bằng chứng faithful.
- Mutation tests nên đổi `<`↔`<=`, bỏ`not`, bỏantecedent,đổiPRE↔POST,chuyểnSTATE↔CODE_ASSERT và thay dòng/region. Bộ audit phải phát hiện ý nghĩa bị đổi; đúngnhãn cuối chưa đủ vì câuTRUE khác cũng có thểTRUE.
- Counterexample từ chương trình chỉ đánh giá truth củaclaimIR. Nó không chứng minh claimIR đúngnghĩaCoT. Không dùng counterexample để sửa mộtfalseCoT thànhclaimTRUE; giữlỗigốc vàsửa riêng lỗidịch nếu có bằngchứngfidelity.

### Gaps
- Những paper toánLean/Isabelle không chứng minh phươngpháp sẽ cải thiện mức cụ thể cho PythonCoT, SMTPRE/POST, MiniCPMTokenLab. Cần ablation trongdomainđích.
- Backtranslation vàLLMaudit có thể cùng bỏ sót ý; dùngcùngmodel khôngtạo raoracleđộclập.

## Đánh giá module thay thế thế nào

### Takeaway
Nếu thay nguyên module, BaselineA direct-SMT là ứng viên duy nhất đã có bằng chứng local trên cùng một phần CoT; nó vẫn cần audit fidelity. Hai hướng nghiên cứu khác là domain-trained semantic parser và multi-candidate formalizer với alignment reranker. Contract generator được tối ưu để tạo hợp đồng đúng với code không tự động phù hợp với nhiệm vụ giữ nguyên cả câu CoT sai.

### Cited Findings
- Trên46paired evaluation programs đã có, direct-SMT BaselineA có15UNKNOWN vàF1TRUE54.55%, so với44UNKNOWN vàF1TRUE6.25% củaProposed; snapshot chưa đầy đủ và chưa kiểm tra đủ fidelity. Nguồn: [paired results](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/methods), [references](/Users/tama/Documents/projects/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/benchmarks/narrative_cot_250_20261205/reference.json).
- NeurIPS2024 SymEq/SemCo tạo nhiều formalizations vàchọn bằngformal consistency cộng semantic backtranslation, nên là một kiếntrúc thaymoduleformalizer cónguồntrựctiếp. Tuyvậy embeddingkhôngphảioracle vàpapernghiêncứutoán,khôngPythonCoT. Nguồn: [paper](https://papers.nips.cc/paper_files/paper/2024/file/6034a661584af6c28fd97a6f23e56c0a-Paper-Conference.pdf).
- FormalAlign huấn luyện alignment-aware evaluator trêncặp informal/formal;điều nàyhỗtrợ mộtmodule reranker được huấn luyện, khôngchứngminh modelofftheshelf sẽbiếtPRE/POSThaygroundingPython. Nguồn: [paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/fceedf8c9c0ff51f41b9fe0294ef0070-Paper-Conference.pdf).

### Inferences
- So sánh candidateM0=currentmodule;M1=direct-SMTBaselineA;M2=domain-trainedsemanticparser cópairedCoT/formaldata;M3=multi-candidateformalizer+separatealignmentselector. M2làhướngcầntrainingsetvàevaluationđích,khôngphảiđềxuấtmộtpaperđãchứngminhthắngtrênrepo.
- Mọi module phải nhận nguyênCoT bấtbiến và cùngcode/domain, biểu diễn mọi factualclause hoặc tuyênbốUNKNOWNcho phầnchưabiểudiễn. SMTbackendđượcgiữchung,nếuđịnhdạngcho phép;với khácbackend,cầnbáoriêng đểtránhlẫnhiệuứngtranslatorvàsolver.
- Roundtrip formal→NL→formal có một giới hạn logic: nếu vòng được neo vàoformalization do chínhtranslatorvừatạo, sựtươngđươnggiữaF0vàF1chỉchứngminh vòngkhép kín so vớiF0,khôngchứngminhF0đúngýNLgốc. Ví dụNLgốc `x>=0 AND y>=0`,dịchsaiF0=`x>=0`,backtranslate rồi reformalize F1=`x>=0`:SMTchứngminhF0↔F1nhưngvẫnbỏyclause. Đây làvídụphảnchứngsuyluậnlogic,khôngphảikếtquảthựcnghiệmchốngmộtpapercụthể. NếuF0làtrustedgoldreference,roundtripcóthểkiểmconsistencyvớireferenceđó,nhưngsựnốiNLCoTmớivàreferencevẫncầnkiểm. SaiPRE/POST/anchorcũngcóthểổnđịnhqua vòngdịch. Lập luận phù hợp cảnhbáovềstructure/fidelitytrong[SAE](https://arxiv.org/html/2610.25018v3),nhưngkhôngđồngnhấtcụthểvớiimplementationRoundtripcủapaperkhác.
- VìvậyRoundtripAutoformalization,Logic-LM++semanticbacktrackinghaycáccontract-basedfrontendsnênlàcácứngviên**thaymoduleđểthửnghiệm**,khôngphảiphươngphápđãbiếtgiảmtấtcảUNKNOWNhoặctăngF1trênrepo. Benchmarkcầnkiểmriêngfalse-preservation,clausecoverage,timing/groundingvàfidelityngoàikếtquảSMT.
- Modulecontractgeneration phải vượtfalse-preservationtest:CoTnói sai x tăng2 dùcode tăng1→translationvẫnphải chứa tăng2 vàbịbácbỏ. Moduletựsửa thành tăng1hoặctạo hợpđồng luônprovable khôngđúngnhiệmvụ. SolverfeedbackđểchọncandidateTRUE làròrỉnhãnchânlýtừcode vàđánhđổmụcđíchauditCoT.
- Chuẩnhóa interface rồi đánhgiá faithfulclausecoverage, formalizationfidelity trên goldpair/mutationtest, endtoendUNKNOWN, F1 vàTNfromUNKNOWNriêng. Ghi calls/tokens;so sánh equal-cost hoặc quality-costcurve khi modulescóbudgets khácnhau.
- Chọn module trêndevelopment15hoặc tậpdevelopmentmới. Vìdiagnostics của235đãđượcđọcđểchọnthiếtkế, lầnso sánh sautrên235nên gọiexploratory; cần bộtestmớikhóatrướcđểkếtluậnkháiquát. Khôngtune dựatrênfinalF1rồigọiđó làholdout.
- Goldformalizationablation bypasstranslator cóthểxácđịnh backendceiling:goldclaim giữđúngnghĩaCOTkểcảFALSE, SMTchấmprogramvsgoldclaim. Phầnnàyphânbiệttìnhhuốngtranslatorlàmnghẽnvới backendkhônghỗtrợ,khôngtrộnvàometricendtoend.

### Gaps
- Chưa cóhuman-goldaudittoànbộdirect-SMToutputs; lợi thếF1tạmthờikhôngchứngminhM1faithfulnhất.
- Chưa đọcprimaryLogic-LM++hayNL2Contract trongscopeagentnày; khôngđượcgánthànhcôngcụthểchochúng. Haiagentkhácđangkiểmchứngcandidatepapers.
- Khôngmodulehoặcexperimentthaythếnàođượcthựcthi:benchmarkvẫndừng.
