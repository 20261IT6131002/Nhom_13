# Nghiệm thu hệ thống tài khoản — Phase 1L.5

## Phạm vi và môi trường

Kiểm thử hệ thống tài khoản, phân quyền Admin/User và nghiệp vụ đăng ký
qua ứng dụng Tkinter. Baseline tại commit
`37e8a732300e8983a4790561a0f8271782510be4` là 521 test. Chạy lại trước khi sửa
đạt 521/521 trong 135,55 giây, exit code 0.

Môi trường chạy là Windows, Python 3.14.5, Tkinter/ttk và MySQL thật.
Runner xác minh schema 10 bảng của `event_management_test` và tài khoản
`event_test` trước khi chạy. Kết nối test kiểm tra lại database, tài khoản
và quyền trên mỗi connection. Fixture có tiền tố riêng và được dọn theo FK.
Hai runner chặn SMTP thật. Kết quả kiểm tra cú pháp Python 3.11 chỉ xác nhận
cú pháp, còn lần chạy kiểm thử dùng Python 3.14.5.

## Kiến trúc E2E

`AuthenticationMySQLE2ETests` gọi `app.main()`. Test dùng root Tkinter có
sẵn để kiểm soát vòng đời, thay điểm nạp cấu hình bằng `load_test_config`
và dùng `TestDatabaseClient` cho kết nối. Test giữ instance controller
thật để quan sát trạng thái phiên. Bộ chờ Tkinter bơm event qua
`root.update()` trong thời hạn hữu hạn thay cho `mainloop()` chặn.
Launcher, controller, AuthService, service nghiệp vụ, repository và
giao dịch MySQL đều chạy code thực tế. Test chỉ trả lời hộp thoại xác
nhận tự động và dùng một cổng đồng bộ để giữ kết quả đọc MySQL thật.

Kiểm tra dữ liệu quan trọng dùng truy vấn MySQL độc lập. Test đua chỗ
và thay đổi khi chờ khóa dùng barrier hoặc event có timeout. Trường hợp
Admin khóa User đang đăng nhập dùng hai cửa sổ và hai AuthService độc
lập để kiểm tra thu hồi qua dữ liệu xác thực lưu trong MySQL.

## Ma trận coverage và khoảng trống

| Yêu cầu | Trước Phase 1L.5 | Bằng chứng hiện tại |
|---|---|---|
| Khởi động thiếu hoặc sai cấu hình, MySQL không kết nối, schema thiếu `accounts`, phục hồi | Có kiểm tra component và cấu hình, thiếu launcher MySQL | `AuthWidgetTests.test_setup_errors_and_retry_do_not_open_dashboard`, `DatabaseConfigTests`, E2E-01/02 xác minh schema hợp lệ và trạng thái chưa bootstrap |
| Bootstrap Admin, đăng nhập, username/email, đăng xuất | Test service, CLI và UI chạy riêng | E2E-01/02 qua launcher, `BootstrapScriptTests`, `test_concurrent_bootstrap_creates_only_first_admin` |
| Username và email trùng, email attendee cũ, rollback | Có rollback MySQL, thiếu hai username tranh cùng email | `test_duplicate_registration_rolls_back_and_keeps_legacy_attendee`, hai test `test_concurrent_registration_…` trong `test_accounts_mysql.py` |
| Username/email sai, mật khẩu 14/15/128/129 ký tự, Unicode, khoảng trắng và xác nhận sai | Đã có | `PasswordTests`, `test_invalid_signup_and_role_rejected_before_transaction`, `test_registration_validation_and_backend_error_preserve_public_fields` |
| Tài khoản lạ, sai mật khẩu, bị khóa, giới hạn thử, alias luân phiên | Đã có service và mock | `test_unknown_wrong_locked_and_invalid_hash_fail_equally`, `test_throttles_username_and_email_together_with_bounded_unknowns`, E2E-06/07 |
| Nhấn đăng nhập/đăng ký lặp, lỗi truy vấn, thông báo an toàn | Đã có UI mock | `test_enter_repeat_and_stale_login_revokes_result`, `test_login_errors_safe_and_auth_kept_across_public_screens`, `test_registration_validation_and_backend_error_preserve_public_fields`, E2E-02 |
| 57 API nghiệp vụ Admin, 3 API tài khoản, 7 API User | Có kiểm tra trực tiếp, thiếu kiểm chứng wiring MySQL với cả hai vai trò | `test_all_admin_methods_verify_then_forward_only_for_admin`, `test_every_admin_endpoint_denies_missing_unknown_user_and_db_failure`, `test_all_endpoints_fail_closed_before_queries_or_writes`, E2E-01/02/04/06 |
| User không đọc dữ liệu quản trị, quản lý tài khoản, ghi hộ người khác, tự check-in hoặc gửi email | Đã có unit và MySQL | `test_protected_admin_pipeline_and_user_denials_on_mysql`, allowlist và projection trong [ma trận quyền](authorization.md), E2E-02/04 |
| Projection công khai, draft, cancelled, completed, mốc bắt đầu và hết chỗ | Đã có MySQL và unit | `test_public_queries_share_boundary_and_keep_full_events`, `test_public_projection_keeps_full_events_and_parameterizes_filters`, E2E-03 |
| Quyền sở hữu khi đọc/hủy và kiểm tra lại sau khóa | Đã có | `test_registration_ownership_cancel_retry_and_admin_report`, `test_user_cancel_rechecks_owner_after_lock_and_rolls_back`, E2E-04/05/08 |
| Vòng đời phiên 30 phút/8 giờ, touch chủ động và thụ động | Có mốc chính, thiếu biến thể hoạt động ngay trước ngưỡng rồi hết hạn | `test_idle_and_absolute_expiration`, `test_passive_session_check_does_not_extend_idle_expiration`, `test_activity_at_last_second_extends_idle_but_expired_token_stays_expired` |
| Đổi mật khẩu, khóa/mở khóa, phiên cũ hoặc yêu cầu chờ | Có service, chưa nối toàn luồng | E2E-06/07/08, `test_rechecks_start_status_and_session_at_write_entry`, `test_work_submitted_before_revocation_is_denied_when_it_starts` |
| Cạnh tranh khi đăng ký, khóa chéo Admin, cùng event/attendee, hết chỗ | Đã có | `test_concurrent_admin_locks_leave_one_active_admin`, `test_concurrent_duplicate_requests_leave_one_row`, `test_last_seat_is_atomic_for_user_user_and_admin_user` |
| Hủy cùng lúc đăng ký lại, đổi trạng thái và đến `start_at` trong lúc chờ khóa | Có thao tác tuần tự và kiểm tra deadline, thiếu khóa thật trong các tình huống này | `test_cancel_and_reactivation_race_preserves_one_original_row`, `test_booking_checks_time_and_status_after_waiting_for_venue_lock` |
| SMTP, pending, quyền gửi, hạn gửi, gửi lặp hoặc kết quả chưa rõ | Đã có chốt và sender giả | `test_protected_admin_pipeline_and_user_denials_on_mysql`, `test_work_submitted_before_revocation_is_denied_when_it_starts`, `test_send_deadline_is_exclusive`, `test_unknown_and_history_write_failure_never_resend`, `EmailWidgetTests` |
| Dashboard, tài khoản, User Portal, lịch sử, hồ sơ, đổi mật khẩu, layout ba kích thước | Có test widget riêng | E2E-01 đến 08, `AccountWidgetTests`, `UserPortalWidgetTests`, `test_three_window_sizes_show_forms_and_registration_controls` |
| Worker chậm, chuyển màn hình, đóng dialog, ghi khi đăng xuất và callback cũ | Có mock và test vòng đời, thiếu kết quả MySQL thật đến muộn sau đổi tài khoản | E2E-08, `test_logout_waits_for_important_worker_and_new_user_gets_clean_screen`, `test_close_does_not_wait_for_a_read_only_worker`, `test_close_waits_for_batch_at_each_write_and_send_boundary` |
| Mọi mức DPI, driver treo thật, cài đặt sạch 001 → 002 | Giới hạn môi trường | Chuyển tiếp về Phase 1K.2C và 1K.3 theo phạm vi bên dưới |

Kiểm thử trực tiếp từng điểm vào xác nhận các guard phân quyền. Các ca
MySQL và launcher kiểm chứng trên những nghiệp vụ nêu trong bảng.
Các tình huống cấu hình và lỗi kết nối được mô phỏng ở lớp kiểm thử
thành phần. Ma trận ghi nhận coverage theo yêu cầu và không đo tỷ lệ
bao phủ dòng mã.

## Kịch bản launcher trên MySQL

| Mã | Test trong `AuthenticationMySQLE2ETests` | Xác nhận |
|---|---|---|
| TC-E2E-01 | `test_admin_bootstrap_login_dashboard_and_logout` | Bootstrap fixture, Dashboard thật, menu Admin, logout làm token hết hiệu lực. |
| TC-E2E-02 | `test_signup_and_login_with_username_and_email` | Tạo đúng account/attendee từ widget, role User, đăng nhập lần lượt bằng username và email. |
| TC-E2E-03 | `test_user_booking_admin_report_cancel_and_reactivation` | Admin tạo nháp rồi lên lịch qua form, User đăng ký từ portal, MySQL giữ đúng một dòng và hết chỗ. |
| TC-E2E-04 | Cùng test TC-E2E-03 | Tên sự kiện, người tham dự, trạng thái, tổng đăng ký hợp lệ và người tham dự duy nhất xuất hiện ở Admin. |
| TC-E2E-05 | Cùng test TC-E2E-03 | User hủy, giữ lịch sử, giải phóng chỗ, đăng ký lại đúng mã và giờ gốc. |
| TC-E2E-06 | `test_admin_lock_revokes_another_launcher_session_and_unlock_requires_login` | Khóa từ cửa sổ Admin, User thực nhận thu hồi qua API, không đăng nhập khi khóa, mở khóa cần token mới. |
| TC-E2E-07 | `test_password_change_rejects_wrong_password_and_revokes_token` | Mật khẩu hiện tại sai giữ phiên, đổi đúng thu hồi token, MySQL chỉ lưu hash, mật khẩu cũ thất bại và mật khẩu mới dùng được. |
| TC-E2E-08 | `test_switching_user_discards_late_mysql_history_result` | User A đọc lịch sử thật, worker trả muộn sau khi đăng xuất, User B giữ màn hình và dữ liệu của B. |

## Defect Report

Chưa phát hiện lỗi sản phẩm cần sửa trong các ca đã chạy. Đã ghi nhận
một lỗi trong bộ kiểm thử mới.

| Mục | QA-1L5-01 |
|---|---|
| Phân hệ | Bộ chờ Tkinter trong luồng launcher |
| Điều kiện và cách tái hiện | Python 3.14.5, chạy sáu ca launcher với fixture MySQL và đợi sau khi đăng nhập. |
| Kỳ vọng | Test nhận biết màn hình theo vai trò đã mở. |
| Thực tế trước sửa | 0/6 đạt do 6 lần chờ quá hạn. Lượt tái hiện riêng ca Admin cũng hết hạn và đạt 0/1. |
| Mức độ và ưu tiên | Chặn nghiệm thu E2E, xử lý trước khi chạy hồi quy. |
| Nguyên nhân | Phương thức `busy` kế thừa từ Tkinter bị coi là cờ trạng thái của form. |
| Cách sửa và file | Chỉ kiểm tra cờ với `AccountForm` trong `tests/gui/test_authentication_e2e.py`. |
| Regression và trạng thái | Sau sửa, sáu ca launcher đạt 6/6. Mã ứng dụng và assertion nghiệp vụ giữ nguyên. |

## Test Summary Report

| Nhóm | Baseline | Mới | Passed | Thời gian (giây) | Exit code |
|---|---:|---:|---:|---:|---:|
| Unit | 195 | 1 | 196 | 5,96 | 0 |
| Integration MySQL | 87 | 3 | 90 | 61,51 | 0 |
| GUI component | 149 | 0 | 149 | 10,88 | 0 |
| GUI flow mock | 52 | 0 | 52 | 17,58 | 0 |
| GUI flow MySQL | 38 | 6 | 44 | 62,66 | 0 |
| Tổng | 521 | 10 | 531 | 158,59 | 0 |

Lượt rà soát trước commit có 0 Failed, 0 Errors và 0 Skipped. Không
phát hiện cảnh báo Tcl/Tkinter. Integration runner riêng đạt 90/90,
preflight đạt, thời gian toàn lệnh 60,85 giây, exit code 0.
Lượt bàn giao trước đó đạt 531/531 trong 153,12 giây. Integration
runner riêng của lượt đó đạt 90/90 trong 66,42 giây.

Trên MySQL, các ca đua chỗ User/User và Admin/User đều giữ đúng 1 dòng
hợp lệ cho 1 chỗ. Ca hủy cùng lúc đăng ký lại giữ đúng mã, giờ và ghi
chú gốc. Ca đổi trạng thái hoặc đến giờ bắt đầu khi chờ khóa không ghi
đăng ký. Hai username tranh một email chỉ tạo một account/attendee.

Tám ca cạnh tranh và sáu ca launcher được chạy lặp hai lượt độc lập,
giữ nguyên assertion. Lượt 1 đạt 14/14 trong 29,71 giây. Lượt 2 đạt
14/14 trong 31,23 giây và ghi 10 ảnh cửa sổ Tkinter chạy với fixture.
Cả hai lượt có 0 Failed, 0 Errors và 0 Skipped, exit code 0. Không quan
sát thấy lỗi không ổn định trong hai lượt này. Ảnh thứ 11 hiển thị đầu ra
thực tế của runner. Bản văn bản kết quả lưu cùng thư mục tạm.

Ở lượt chốt, ca đổi phiên xác minh worker đã kết thúc và các công việc
`after()` của màn hình cũ đã được hủy. Hai lượt chạy lặp sau thay đổi
đạt 14/14 trong 32,62 và 32,59 giây, mỗi lượt có 0 Failed, 0 Errors,
0 Skipped và exit code 0. Không phát hiện cảnh báo Tcl/Tkinter.

Sau lượt lặp cuối, kiểm tra chỉ đọc xác nhận cả 10 bảng test còn 0 dòng,
quyền vẫn đúng DML trên test và dấu vân tay cấu trúc chín bảng cũ khớp.
Database chính vẫn có chín bảng theo metadata. Hai file cấu hình giữ
nguyên checksum. Không gửi email thật.

## Giới hạn và bàn giao

- Phân quyền desktop bảo vệ các luồng ứng dụng trong môi trường tin cậy.
- Connector đặt timeout **kết nối 5 giây**. Ứng dụng chưa đặt riêng
  `read_timeout` và `write_timeout`, mặc định connector là `None`. Test
  giữ kết quả đọc trong thời hạn hữu hạn sau khi đóng connection và xác
  minh UI vẫn phản hồi. Driver treo thật chưa được kiểm chứng.
- Thu hồi phiên ngăn yêu cầu mới. Batch email đã bắt đầu có thể tiếp tục,
  và thư SMTP đã nhận hoặc giao dịch đã commit không thể hoàn tác chỉ
  bằng thu hồi phiên.
- Database chính chưa migration và test không tạo/xóa schema để kiểm
  tra cài đặt sạch. Cài mới migration 001 → 002 bàn giao Phase 1K.3.
- Bố cục đã được kiểm tra tại 960×600, 1180×720 và 1366×768. Kiểm chứng
  toàn diện DPI và môi trường hiển thị khác bàn giao Phase 1K.2C.
- Phase 1K.2B tiếp nhận kết quả nghiệm thu tài khoản, bộ test và ma trận
  coverage để lập kế hoạch nghiệm thu toàn dự án, bao gồm kiểm thử hiệu
  năng với dữ liệu lớn. Các giới hạn trên tiếp tục được ghi nhận trong
  tài liệu bàn giao.

## Chạy lại

```powershell
python run_integration_tests.py --check
python run_integration_tests.py --run
python run_all_tests.py
```
