# Kiểm thử cài đặt sạch — Phase 1K.3A

## Phạm vi và môi trường đã chạy

Mốc Git trước khi sửa là `a930be746c9d45a84b60902227e47fd2cee6c23c`.
Working tree và index sạch. Preflight dùng `event_management_test` với
tài khoản `event_test`, đúng 10 bảng trống. Baseline 536/536 đạt trong
161,58 giây, exit code 0, gồm 196 Unit, 90 Integration MySQL,
150 GUI component, 56 GUI flow mock và 44 GUI flow MySQL.

Máy Windows 11 build 22000, Python 3.14.5, Tcl/Tk 8.6.15 và
MySQL 26.7.0 đang chạy sẵn. Clone qua GitHub và checkout detached tại
đúng mốc trên. Bản clone thử có khoảng trắng và tiếng Việt trong đường
dẫn. Tạo venv từ trình thông dịch Python đã cài và cài package bằng pip
26.1.1. Bản clone có môi trường và dữ liệu riêng. Toàn bộ phép thử diễn
ra trên cùng máy.

| Nhóm | Kết quả |
|---|---|
| Thư viện chuẩn | Tkinter/ttk, unittest, pathlib, decimal, smtplib và các module chuẩn khác. Tkinter cần bản cài Python kèm Tcl/Tk. |
| Package bắt buộc | `mysql-connector-python==26.10.0`, `python-dotenv==1.2.2`. |
| Kiểm thử và benchmark | Dùng hai package của ứng dụng và thư viện chuẩn. Không cần package bổ sung hoặc hệ thống build. |
| Package đã cài | Connector 26.10.0 với wheel Windows x64 CPython 3.14, dotenv 1.2.2. Hai package khai báo Python ≥3.10 trong metadata. Lượt tải mới từ PyPI dùng `--no-cache-dir`, `pip check` và import qua venv mới đều đạt. |
| Python 3.11 | Launcher Windows chỉ liệt kê 3.14. Kiểm tra cú pháp dành cho 3.11 không thay thế kiểm thử runtime. |

## Lỗi tái hiện và cách sửa

| Mã | Kết quả rà soát | Thay đổi |
|---|---|---|
| K1-07 | Các lệnh ví dụ trong hướng dẫn MySQL test trỏ tới thư mục riêng của máy phát triển. | Giữ PowerShell tại thư mục repository và dùng `SOURCE` với đường dẫn tương đối. |
| INSTALL-02 | pip thoát mã 2 với `UnicodeEncodeError` khi PowerShell thu log và thư mục clone có chữ tiếng Việt. | README dùng `python -X utf8 -m pip install --progress-bar off`. Venv mới cài đúng hai package đã ghim. |
| INSTALL-03 | Hướng dẫn chạy test thành phần trực tiếp bỏ thiếu đường dẫn trợ giúp GUI. Hướng dẫn test MySQL còn lẫn mốc 9 bảng cũ. | Dùng hai nhóm có sẵn trong runner để nạp đúng đường dẫn. Mô tả 10 bảng, ba tệp sinh ra và quyền hiện hành. Số liệu lịch sử được giữ. |

Launcher, hai CLI và trình sinh SQL lấy thư mục dự án từ `__file__`.
`run.bat` chuyển thư mục theo vị trí của chính nó. Bản cài lấy package từ
`requirements.txt`, cấu hình từ mẫu được Git theo dõi và Tcl/Tk từ
trình thông dịch. Dashboard và benchmark dùng Tkinter hiện có. Segoe UI
là lựa chọn giao diện trên Windows. Chưa đánh giá bố cục khi thay font.
Đường dẫn riêng trong tài liệu benchmark và ảnh lịch sử được giữ để
đối chiếu minh chứng, không tham gia khởi động hoặc cài đặt.

## Smoke test từ clone

- `main.py` được chạy từ thư mục làm việc khác. Tkinter mở tới màn hình
  đăng nhập và báo thiếu cấu hình an toàn, nút Thử lại kết nối hiển thị.
  Hai ca với `.env` vắng mặt và với mẫu để trống đều đạt. Phép đo dùng
  Tkinter thật, theo dõi controller và đặt chốt để mọi kết nối MySQL
  ngoài dự kiến làm test lỗi.
- `run.bat` được thực thi từ thư mục khác. Script chọn đúng venv của
  clone, mở trạng thái thiếu cấu hình trên Tcl/Tk 8.6.15 và thoát mã 0.
- `check_database.py` trả 2 khi thiếu cấu hình. Runner integration trả
  2 khi chưa có `.env.test`. `prepare_test_database.py` tạo file có
  định nghĩa 10 bảng và 10 grant test trong đúng clone dù CWD khác.
- `bootstrap_admin.py` trả 1 khi thiếu cấu hình và từ chối tên schema
  diễn tập ngoài allowlist trước khi kết nối. Review xác nhận script
  đối chiếu tên đích, yêu cầu nhập lại và dùng `getpass` với chốt chống
  echo. Service dùng khóa MySQL để kiểm tra Admin hiện có trước khi
  thêm. Unit và integration hiện có bao phủ cả tranh chấp bootstrap.
- Không chuyển `.venv`, `.env`, `.env.test`, cache hoặc bản sao
  database từ môi trường phát triển. Hướng dẫn và kiểm tra Git xác
  nhận chỉ theo dõi hai mẫu cấu hình trống thông tin xác thực.

## Rà soát 001 và 002

001 chọn đích trong chính nội dung file và tạo chín bảng InnoDB theo
thứ tự bảng cha trước bảng con. 002 dùng database của phiên hiện tại
và tạo `accounts` với tham chiếu tới `attendees.attendee_id`.
Các khóa ngoại dùng kiểu `INT UNSIGNED` nhất quán. Cả hai file dùng
`utf8mb4_0900_ai_ci` ở cấp bảng. Một số cột tài khoản dùng ASCII
với collation được chỉ định riêng. Source có PK, FK, UNIQUE, CHECK và
chỉ mục phục vụ lọc. Audit đối chiếu các ràng buộc với metadata của
database test đã có. Đây là kiểm chứng cấu trúc hiện hữu.

`CREATE DATABASE IF NOT EXISTS` trong 001 chỉ áp dụng cho database.
Các `CREATE TABLE` của 001 và 002 sẽ lỗi nếu bảng cùng tên đã tồn tại.
Nếu một file dừng giữa chừng, kiểm tra bảng đã được tạo. DDL đã thành
công có thể tồn tại sau lỗi ở câu tiếp theo. Trên instance diễn tập
được duyệt, dừng và xuất metadata lỗi trước khi chọn recovery hoặc
hủy môi trường. Dùng
[tài liệu chạy SQL theo file của MySQL](https://dev.mysql.com/doc/refman/8.4/en/mysql-batch-commands.html)
và [tài liệu khóa ngoại](https://dev.mysql.com/doc/refman/8.4/en/create-table-foreign-keys.html).

## MySQL cô lập trên cổng 3307

### Trạng thái sau khi phê duyệt

Preflight xác nhận cổng 3307 trống và service `MySQL267` vẫn chạy.
Truy vấn chỉ đọc trên cổng 3306 xác nhận `event_management` có đúng
9 bảng. `event_management_test` có đúng 10 bảng, 0 dòng trên cả 10
bảng và quyền của `event_test` đạt chốt hiện có.
Đã tạo thư mục diễn tập riêng, giới hạn ACL cho người vận hành và
ghi `my.ini`. Data directory đang trống. Hai file cấu hình của
repository chính giữ nguyên và SHA-256 được lưu trong
[minh chứng preflight](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-preflight.txt).
SHA-256 của minh chứng là
`A68A7F26340652F3FFF68C07F1233E931AEB53B05ED14363104F0A875A31E24C`.

Clone `Nghiệm thu UTF8` ở đúng mốc Git trên, chỉ có thay đổi tài
liệu từ lượt trước. Mã nguồn, SQL, runner và test khớp HEAD.
Kiểm tra import và `pip check` trong venv của clone đạt. Cả
`.env` và `.env.test` trong clone đều chưa tồn tại.
Đã kiểm tra đầu ra của trình sinh SQL trong bộ nhớ. SQL nhắm đúng
`event_management_test`, có 10 bảng, 10 PK, 10 FK, 9 UNIQUE,
20 CHECK, 11 index khai báo rõ tên và 10 grant DML theo bảng.
Kiểm tra này chưa chạy DDL trên MySQL 3307.

Bước đang chờ là người vận hành chạy mục 1 và phần đổi mật khẩu
ở mục 2 trong cùng một PowerShell trên máy. Mật khẩu tạm do MySQL
hiển thị tại terminal, dùng đúng một lần với dấu nhắc `--password`.
Giữ mật khẩu mới tại máy. Khi xong, chỉ báo kết quả và exit code.
Migration, Bootstrap Admin, launcher có MySQL, hai runner và
cleanup vẫn chờ lượt thực thi.

Ở lượt tiếp theo, kiểm tra trực tiếp trên máy vẫn thấy cổng 3307
chưa có listener. Thư mục diễn tập đã duyệt có `my.ini` và data
directory trống, chưa có `mysqld.pid` hay `data/auto.cnf`. Chương
trình nghiệm thu từ chối trước khi hỏi mật khẩu hoặc kết nối SQL.
Chỉ tiếp tục khi listener, PID và UUID đều khớp đúng thư mục này.

Sau khi mục 1–2 đạt, chạy lệnh sau trong PowerShell tương tác trên
máy. Chương trình tạm nằm trong thư mục Git bỏ qua. Nó gom các dấu
nhắc nhập kín, tự điền các trường fixture của CLI và dùng venv của
clone để chạy migration, launcher, E2E, hồi quy và cleanup.
Minh chứng được lưu thành thư mục `mysql-3307-*` riêng dưới thư mục
minh chứng. Chỉ báo thư mục kết quả hoặc lỗi đã loại thông tin nhạy cảm.

```powershell
& 'D:/Desktop/Nhom_13/clean-install-validation/Nghiệm thu UTF8/.venv/Scripts/python.exe' -X utf8 'D:/Desktop/Nhom_13/Nhom_13/work/mysql-test/finish_clean_install.py'
```

### Tiếp tục sau khi launcher bị timeout

Lượt `mysql-3307-20261130-004046` đã chạy 001–002 thành công.
Hai schema có đúng số bảng, khóa, ràng buộc và index khai báo.
Lệnh kiểm tra database thoát 0. Bootstrap CLI tạo đúng một Admin
và từ chối lần hai với mã 1.

Timeout xuất phát từ bước chụp ảnh launcher. `PrintWindow` gửi
thông điệp tới cửa sổ, trong khi callback Tkinter chờ tiến trình
chụp ảnh theo cách đồng bộ. Tiến trình chụp ảnh hết hạn sau 12 giây
và callback thoát trước khi đóng cửa sổ, khiến tiến trình launcher
chờ đến hạn 120 giây. Trình nghiệm thu tạm đã được sửa để tiếp tục
xử lý sự kiện Tkinter khi chụp và đóng launcher cả khi gặp lỗi.
Kiểm tra trên cửa sổ Tk thật đã tạo được PNG. Mã ứng dụng giữ nguyên.

Dùng `--resume` với thư mục minh chứng của lượt trên. Chế độ này
kiểm tra PID, UUID, hai schema và Admin hiện hữu, rồi thay mật khẩu
tạm cho hai tài khoản MySQL giới hạn quyền trên 3307 vì cấu hình
clone từ lượt trước đã được dọn. Mật khẩu root 3307 vẫn nhập kín
một lần tại terminal. Lượt tiếp tục bỏ qua migration và Bootstrap.
Kết quả lượt tiếp tục được ghi trong mục kết quả cuối bên dưới.

### Khảo sát chỉ đọc

| Kiểm tra | Kết quả |
|---|---|
| Server hiện tại | MySQL 26.7.0. Service Windows `MySQL267` đang chạy. Classic protocol là 3306, X Protocol có listener 33060. Data directory hiện tại là `C:/ProgramData/MySQL/MySQL Server 26.7/Data/`. |
| Cổng 3307 | Chưa thấy listener TCP hoặc dải loại trừ IPv4 bao gồm 3307. Kiểm tra lại ngay trước khi khởi động vì trạng thái có thể thay đổi. |
| Công cụ | Có `mysqld.exe`, `mysql.exe`, `mysqladmin.exe` và `mysqldump.exe` 26.7.0 trong `C:/Program Files/MySQL/MySQL Server 26.7/bin/`. Kiểm tra tùy chọn bằng `--help` đạt. |
| Windows và đĩa | Token khảo sát không nâng quyền Administrator. ACL thư mục cha trên ổ D hiển thị FullControl cho tài khoản hiện tại. Ổ D còn khoảng 175,55 GiB, ổ C còn 8,66 GiB. |
| Docker | Có CLI 29.8.2. Docker engine không phản hồi qua named pipe và service Docker đang dừng. |
| Python | Có Python 3.14.5. Python 3.11 runtime chưa được kiểm chứng. |

Chọn **mysqld độc lập trên 127.0.0.1:3307**, dùng binary có sẵn và
dữ liệu mới dưới `D:/Desktop/Nhom_13/mysql-clean-1k3a/data`. Các tệp
cấu hình, PID, log và clone đều ở dưới cùng thư mục diễn tập trên ổ D.
Tiến trình chạy với tài khoản Windows hiện tại khi ACL cho phép.
Cách này dùng schema chuẩn `event_management` trên instance mới và
giữ nguyên chốt bootstrap. [MySQL trên Windows với nhiều instance](https://dev.mysql.com/doc/refman/8.4/en/multiple-windows-command-line-servers.html)

**Toàn bộ lệnh bên dưới chỉ để phê duyệt.** Hãy chạy các khối PowerShell
theo thứ tự trong cùng terminal riêng sau khi người dùng duyệt.
Terminal thao tác mật khẩu phải hỗ trợ nhập kín và không bật transcript.

### 1. Tạo cấu hình và khởi động tiến trình riêng

```powershell
$oldUuid = '9e91aaca-afe1-11f1-b8c3-04d4c4eb6439'
$port = 3307
$lab = 'D:/Desktop/Nhom_13/mysql-clean-1k3a'
$base = 'C:/Program Files/MySQL/MySQL Server 26.7'
$data = (Join-Path $lab 'data').Replace('\','/')
$ini = Join-Path $lab 'my.ini'
$pidFile = (Join-Path $lab 'mysqld.pid').Replace('\','/')
$mysqld = Join-Path $base 'bin/mysqld.exe'
$mysql = Join-Path $base 'bin/mysql.exe'
$mysqladmin = Join-Path $base 'bin/mysqladmin.exe'
function Get-LabListener([int]$Number) {
    netstat.exe -ano -p tcp | ForEach-Object {
        if ($_ -match "^\s*TCP\s+(\S+):${Number}\s+\S+\s+LISTENING\s+(\d+)\s*$") {
            [pscustomobject]@{ Address = $Matches[1]; ProcessId = [int]$Matches[2] }
        }
    }
}
if (@(Get-LabListener $port).Count) { throw 'Cổng đã được dùng.' }
$expectedIni = @"
[mysqld]
basedir=$base
datadir=$data
port=$port
bind-address=127.0.0.1
mysqlx=OFF
skip-log-bin
general_log=OFF
slow_query_log=OFF
secure-file-priv=NULL
pid-file=$pidFile
log-error=$lab/mysqld-error.log
"@
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
if (-not (Test-Path -LiteralPath $lab)) {
    New-Item -ItemType Directory -Path $lab -ErrorAction Stop | Out-Null
    icacls.exe $lab /inheritance:r /grant:r "*${sid}:(OI)(CI)F"
    if ($LASTEXITCODE) { throw 'Không xác nhận được quyền thư mục riêng.' }
    New-Item -ItemType Directory -Path $data -ErrorAction Stop | Out-Null
    $expectedIni | Set-Content -LiteralPath $ini -Encoding ascii -ErrorAction Stop
}
foreach ($itemPath in @($lab, $data, $ini)) {
    $item = Get-Item -LiteralPath $itemPath -ErrorAction Stop
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Đường dẫn diễn tập bị chuyển hướng.'
    }
}
$acl = Get-Acl -LiteralPath $lab
$ownerSid = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
if ($ownerSid -ne $sid -or -not $acl.AreAccessRulesProtected -or
    (Get-Content -LiteralPath $ini -Raw).Trim() -ne $expectedIni.Trim() -or
    (Get-ChildItem -LiteralPath $data -Force) -or (Test-Path -LiteralPath $pidFile)) {
    throw 'Chủ sở hữu, ACL, cấu hình hoặc trạng thái thư mục không khớp.'
}

# Chạy riêng bước sau trong terminal của người vận hành, tắt transcript.
& $mysqld --no-defaults --initialize --console "--basedir=$base" "--datadir=$data"
if ($LASTEXITCODE) { throw 'Initialize lỗi. Dừng để kiểm tra thư mục riêng.' }
if (@(Get-LabListener $port).Count) { throw 'Cổng đã được giữ sau initialize.' }
$server = Start-Process -FilePath $mysqld -ArgumentList @("--defaults-file=$ini", '--no-monitor') -PassThru -WindowStyle Hidden
$deadline = (Get-Date).AddSeconds(45)
do {
    if ($server.HasExited) { throw 'mysqld diễn tập thoát. Xem mysqld-error.log.' }
    if ((Test-Path -LiteralPath $pidFile) -and @(Get-LabListener $port).Count) { break }
    Start-Sleep -Milliseconds 300
} while ((Get-Date) -lt $deadline)

function Assert-LabListener {
    $listener = @(Get-LabListener $port)
    if ($server.HasExited -or $listener.Count -ne 1 -or
        $listener[0].Address -ne '127.0.0.1' -or $listener[0].ProcessId -ne $server.Id -or
        -not (Test-Path -LiteralPath $pidFile) -or
        [int](Get-Content -LiteralPath $pidFile -Raw) -ne $server.Id) {
        throw 'Không xác minh được listener và PID của MySQL diễn tập.'
    }
}
Assert-LabListener
$uuidFile = Get-Content -LiteralPath (Join-Path $data 'auto.cnf') -Raw
$labUuid = [regex]::Match($uuidFile, '(?im)^server-uuid\s*=\s*([0-9a-f-]{36})\s*$').Groups[1].Value
if (-not $labUuid -or $labUuid -eq $oldUuid) { throw 'UUID của instance diễn tập không hợp lệ.' }
$common = @('--no-defaults', '--no-login-paths', '--protocol=TCP', '--host=127.0.0.1',
            "--port=$port", '--ssl-mode=REQUIRED', '--default-character-set=utf8mb4')
$admin = $common + @('--user=root', '--password')
```

`--initialize --console` tạo mật khẩu tạm của `root@localhost` cho
instance mới. Người vận hành giữ mật khẩu tạm tại máy. Không thu
output của lệnh này vào log minh chứng. `mysqlx=OFF` tránh tranh
cổng 33060. Quy tắc `--no-defaults` khi khởi tạo và `--defaults-file`
khi chạy tách cấu hình khỏi service hiện tại.
[Khởi tạo data directory MySQL](https://dev.mysql.com/doc/refman/8.4/en/data-directory-initialization.html)

### 2. Xác nhận đích và đổi mật khẩu tạm

Lần kết nối đầu, MySQL yêu cầu đổi mật khẩu hết hạn. Trước lệnh đó,
đối chiếu listener, PID và UUID trong `auto.cnf` của thư mục mới.
Người vận hành nhập mật khẩu tạm ngay ở dấu nhắc và chỉ giữ mật khẩu
mới tại máy. Các lệnh sau bước này xác minh cả UUID và data directory
do server trả về. [Quản lý mật khẩu MySQL](https://dev.mysql.com/doc/refman/8.4/en/password-management.html)

```powershell
Assert-LabListener
& $mysql @admin --connect-expired-password --execute='ALTER USER CURRENT_USER() IDENTIFIED BY RANDOM PASSWORD'
if ($LASTEXITCODE) { throw 'Đổi mật khẩu tạm thất bại.' }

function Assert-LabServer([string[]]$Access) {
    Assert-LabListener
    $identity = @(& $mysql @Access --batch --raw --skip-column-names --execute='SELECT @@server_uuid, @@port, @@datadir')
    if ($LASTEXITCODE -or $identity.Count -ne 1) { throw 'Không đọc được định danh server.' }
    $actualUuid, $actualPort, $actualData = $identity[0] -split "`t", 3
    if (-not $actualData) { throw 'Thiếu data directory trong kết quả.' }
    $actualPath = [IO.Path]::GetFullPath($actualData).TrimEnd([char[]]@(47, 92))
    $expectedPath = [IO.Path]::GetFullPath($data).TrimEnd([char[]]@(47, 92))
    if ($actualUuid -ne $labUuid -or $actualUuid -eq $oldUuid -or
        $actualPort -ne [string]$port -or $actualPath -ne $expectedPath) {
        throw 'Port, UUID hoặc data directory không khớp. Dừng mọi thao tác ghi.'
    }
}

function Invoke-LabSql([string[]]$Access, [string]$Sql) {
    Assert-LabServer $Access
    Assert-LabListener
    & $mysql @Access "--execute=$Sql"
    if ($LASTEXITCODE) { throw 'SQL lỗi. Dừng và kiểm tra trạng thái schema.' }
}
Assert-LabServer $admin
```

Mỗi lần gọi MySQL bằng `--password` có thể nhắc nhập lại mật khẩu.
Giữ kiểm tra PID/UUID trước từng bước ghi. Quyền quản trị MySQL được
dùng ở instance mới để chạy DDL, `CREATE USER`, `GRANT` và dừng
server. Tài khoản ứng dụng và runner có quyền dữ liệu giới hạn.

### 3. Clone riêng và chạy schema 001–002

```powershell
$clone = Join-Path $lab 'repo'
git clone https://github.com/20261IT6131002/Nhom_13.git $clone
if ($LASTEXITCODE) { throw 'Git clone lỗi.' }
Set-Location -LiteralPath $clone
git checkout --detach a930be746c9d45a84b60902227e47fd2cee6c23c
if ($LASTEXITCODE) { throw 'Checkout lỗi.' }
py -3.14 -m venv .venv
if ($LASTEXITCODE) { throw 'Tạo venv lỗi.' }
$python = Join-Path $clone '.venv/Scripts/python.exe'
& $python -X utf8 -m pip install --progress-bar off -r requirements.txt
if ($LASTEXITCODE) { throw 'Cài dependency lỗi.' }
& $python -X utf8 -m pip check
if ($LASTEXITCODE) { throw 'Dependency lỗi.' }

Assert-LabServer $admin
$existing = @(& $mysql @admin --batch --raw --skip-column-names --execute="SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME IN ('event_management','event_management_test')")
if ($LASTEXITCODE -or $existing.Count) { throw 'Không xác nhận được hai schema chuẩn chưa tồn tại.' }
Invoke-LabSql $admin 'SOURCE sql/001_create_schema.sql'
$schemaAdmin = $admin + @('--database=event_management')
Invoke-LabSql $schemaAdmin "SELECT DATABASE(); SHOW FULL TABLES WHERE Table_type = 'BASE TABLE';"
# Chỉ tiếp tục khi đúng event_management với chín bảng cũ.
Invoke-LabSql $schemaAdmin 'SOURCE sql/002_create_accounts.sql'
Invoke-LabSql $schemaAdmin "SELECT DATABASE(); SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'; SHOW CREATE TABLE accounts;"
```

001 chứa `CREATE DATABASE IF NOT EXISTS event_management` và
`USE event_management`. 002 chỉ tạo bảng `accounts`, dùng schema
được chọn từ CLI và tham chiếu `attendees` trong schema đó. Chạy từng
file riêng và dừng khi lỗi. `IF NOT EXISTS` của 001 áp dụng cho tên
database. Nếu DDL lỗi giữa chừng, chụp metadata đã tạo và quyết định
cách phục hồi trên instance diễn tập.
[MySQL chạy SQL từ file](https://dev.mysql.com/doc/refman/8.4/en/mysql-batch-commands.html)

Trong terminal MySQL đã xác minh UUID, port và thư mục dữ liệu, chạy
các truy vấn chỉ đọc sau để đối chiếu schema. Mốc mong đợi là 10 bảng
InnoDB, 10 PK, 10 FK, 9 UNIQUE, 20 CHECK và 11 index được đặt tên bằng
`INDEX` trong SQL. MySQL có thể thêm index phục vụ FK.

```sql
SELECT @@server_uuid, @@port, @@datadir, DATABASE();
SELECT SCHEMA_NAME, DEFAULT_COLLATION_NAME
FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = DATABASE();
SELECT TABLE_NAME, ENGINE, TABLE_COLLATION
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'
ORDER BY TABLE_NAME;
SELECT CONSTRAINT_TYPE, COUNT(*) AS total
FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE()
GROUP BY CONSTRAINT_TYPE;
SELECT TABLE_NAME, CONSTRAINT_NAME, REFERENCED_TABLE_SCHEMA, REFERENCED_TABLE_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME, CONSTRAINT_NAME;
SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME
FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX;
```

### 4. Tài khoản ứng dụng, bootstrap và smoke có MySQL

Mở MySQL bằng `Assert-LabServer $schemaAdmin` rồi
`& $mysql @schemaAdmin`. Kiểm tra lại định danh trong chính phiên SQL
đó trước khi tạo tài khoản. Mật khẩu ngẫu nhiên chỉ được hiển thị ở
terminal của người vận hành.

```sql
SELECT @@server_uuid, @@port, @@datadir, DATABASE();
CREATE USER 'nhom13_install_app'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT, INSERT, UPDATE ON `event_management`.`accounts` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE ON `event_management`.`registrations` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE ON `event_management`.`email_logs` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`venues` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`events` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`attendees` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`expense_categories` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`expenses` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`sponsors` TO 'nhom13_install_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `event_management`.`sponsorships` TO 'nhom13_install_app'@'localhost';
SHOW GRANTS FOR 'nhom13_install_app'@'localhost';
```

Từ clone riêng, sao chép mẫu thành `.env` một lần. Người vận hành
điền mật khẩu riêng vào file bằng trình soạn thảo cục bộ. Giữ
`SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD` và `EMAIL_FROM`
trống. Bỏ biến `DB_*` và SMTP được thừa kế trong terminal diễn tập
để loader không ưu tiên giá trị của môi trường khác.
Nếu mật khẩu ngẫu nhiên của ứng dụng chứa cú pháp nội suy `${...}`,
sinh lại mật khẩu trong phiên quản trị đã xác minh do loader `.env`
có bật nội suy.

```powershell
Set-Location -LiteralPath $clone
if (Test-Path -LiteralPath '.env') { throw 'Clone đã chứa .env.' }
Copy-Item -LiteralPath '.env.example' -Destination '.env'
Get-ChildItem Env: | Where-Object { $_.Name -match '^(DB_|SMTP_)|^EMAIL_FROM$' } |
    ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" }
notepad.exe .env
```

Giá trị cần đặt trong file của clone:

```dotenv
DB_HOST=127.0.0.1
DB_PORT=3307
DB_NAME=event_management
DB_USER=nhom13_install_app
DB_PASSWORD=
```

Sau khi lưu và đóng trình soạn thảo, xác minh cấu hình thật qua
`DatabaseClient` trước khi chạy launcher hoặc bootstrap. Dùng thư mục
clone vì `load_database_config()` lấy `.env` theo vị trí mã nguồn.
Với bước UI thủ công, không chọn Gửi email.

```powershell
$env:PYTHONPATH = Join-Path $clone 'src'
$env:PHASE_INSTALL_UUID = $labUuid
$env:PHASE_INSTALL_DATADIR = $data
function Assert-LabClone([string]$Mode) {
    Assert-LabListener
    @'
import os
import sys
from contextlib import closing
from pathlib import Path
from event_manager.config import load_database_config
from event_manager.database import DatabaseClient

mode = sys.argv[1]
if mode == "app":
    expected_db, expected_user = "event_management", "nhom13_install_app"
    config = load_database_config()
    if os.environ.get("SMTP_HOST") or os.environ.get("EMAIL_FROM"):
        raise SystemExit("SMTP phải để trống trong clone diễn tập.")
else:
    from mysql_support import load_test_config
    expected_db, expected_user = "event_management_test", "event_test"
    config = load_test_config()
if (config.host, config.port, config.database, config.user) != (
    "127.0.0.1", 3307, expected_db, expected_user,
):
    raise SystemExit("Host, port, database hoặc tài khoản clone chưa đúng.")
with DatabaseClient(config).connection() as conn, closing(conn.cursor()) as cur:
    cur.execute("SELECT @@server_uuid, @@port, @@datadir, DATABASE(), CURRENT_USER()")
    uuid, port, datadir, database, user = cur.fetchone()
    if (uuid != os.environ["PHASE_INSTALL_UUID"] or port != 3307
            or Path(datadir).resolve() != Path(os.environ["PHASE_INSTALL_DATADIR"]).resolve()
            or (database, user) != (expected_db, expected_user + "@localhost")):
        raise SystemExit("Định danh MySQL của clone chưa khớp instance mới.")
print("Đã xác minh cấu hình clone và instance diễn tập.")
'@ | & $python -X utf8 - $Mode
    if ($LASTEXITCODE) { throw 'Cấu hình clone không trỏ đúng instance diễn tập.' }
}
Assert-LabClone app
& $python -X utf8 check_database.py
if ($LASTEXITCODE) { throw 'Schema hoặc kết nối ứng dụng chưa đạt.' }
Assert-LabClone app
& $python -X utf8 bootstrap_admin.py --database event_management
if ($LASTEXITCODE) { throw 'Bootstrap Admin chưa đạt.' }
Assert-LabClone app
& $python -X utf8 main.py
```

Bootstrap giữ kiểm tra tên `--database`, schema 10 bảng và xác nhận
nhập lại tên đích. Nhập username, email fixture dạng `@example.invalid`,
họ tên và mật khẩu qua dấu nhắc của CLI. Người vận hành có thể chạy lại
CLI với một bộ thông tin fixture khác để kiểm tra từ chối Admin thứ hai.
Không đưa mật khẩu thật vào log. Giữ tên schema chuẩn thay vì đổi args
hoặc mã xác thực.

Qua launcher, đăng nhập Admin fixture. Tạo địa điểm và sự kiện
`Lab 1K.3A - Hội thảo` với giờ bắt đầu ít nhất hai giờ sau giờ Việt Nam,
sức chứa 1 và trạng thái đã lên lịch. Đăng xuất. Đăng ký tài khoản User
fixture từ UI với email `@example.invalid`, đăng nhập, tìm sự kiện và
đăng ký. Đăng xuất, đăng nhập lại Admin, mở Đăng ký và báo cáo sự kiện
để đối chiếu một dòng `registered` và số đăng ký hợp lệ bằng 1. Đăng
xuất cả hai phiên. Đối chiếu bằng SQL đọc với tài khoản ứng dụng sau khi
xác nhận định danh:

```sql
SELECT @@server_uuid, @@port, @@datadir, DATABASE();
SELECT e.title, r.registration_id, r.status, a.email
FROM registrations AS r
JOIN events AS e ON e.event_id = r.event_id
JOIN attendees AS a ON a.attendee_id = r.attendee_id
WHERE e.title = 'Lab 1K.3A - Hội thảo';
```

### 5. Tự động hóa E2E trên schema test của instance cô lập

Tạo thêm `event_management_test` **trên cùng instance 3307** nếu được
duyệt chạy runner. Giữ riêng hai schema vì ca E2E bootstrap cần database
test không có Admin trước đó. Từ clone, sinh SQL bằng runner chuẩn,
sau đó áp dụng hai file sinh ra trên instance vừa xác minh:

```powershell
& $python -X utf8 prepare_test_database.py
if ($LASTEXITCODE) { throw 'Tạo SQL test lỗi.' }
Invoke-LabSql $admin 'SOURCE work/mysql-test/create_schema.sql'
Invoke-LabSql $admin "CREATE USER 'event_test'@'localhost' IDENTIFIED BY RANDOM PASSWORD"
Invoke-LabSql $admin 'SOURCE work/mysql-test/grant_test_user.sql'
Invoke-LabSql $admin "SHOW GRANTS FOR 'event_test'@'localhost'"
if (Test-Path -LiteralPath '.env.test') { throw 'Clone đã chứa .env.test.' }
Copy-Item -LiteralPath '.env.test.example' -Destination '.env.test'
notepad.exe .env.test
```

Đặt `TEST_DB_HOST=127.0.0.1`, `TEST_DB_PORT=3307`,
`TEST_DB_NAME=event_management_test` và `TEST_DB_USER=event_test`
trong clone. Nhập `TEST_DB_PASSWORD` của instance mới tại máy. Grant
sinh sẵn chỉ cấp SELECT, INSERT, UPDATE, DELETE trên từng bảng test.
Bootstrap đọc `DB_PORT` qua `src/event_manager/config.py`. Runner đọc
`TEST_DB_PORT` qua `tests/integration/mysql_support.py` và giữ kiểm tra
tên, role, quyền trên từng kết nối. Chốt sẵn có kiểm tra tên schema và
tài khoản. Bước `Assert-LabClone test` bổ sung xác nhận host, port,
UUID, data directory với chính file clone trước khi gọi runner.

```powershell
$env:PYTHONPATH = @((Join-Path $clone 'src'), (Join-Path $clone 'tests/integration')) -join ';'
Assert-LabClone test
& $python -X utf8 run_integration_tests.py --check
if ($LASTEXITCODE) { throw 'Preflight test lỗi.' }
Assert-LabClone test
& $python -X utf8 run_all_tests.py --group gui_mysql
if ($LASTEXITCODE) { throw 'GUI MySQL có lỗi hoặc skip.' }
Assert-LabClone test
& $python -X utf8 benchmarks/performance_benchmark.py --check
if ($LASTEXITCODE) { throw 'Không xác nhận được 10 bảng test đã trống.' }
```

Nhóm này dùng launcher, service, SQL và transaction thật. Các ca trong
`AuthenticationMySQLE2ETests` bao phủ bootstrap qua
`bootstrap_first_admin`, đăng nhập Admin, đăng ký User qua widget,
đăng nhập User, tạo và lên lịch sự kiện qua widget, đăng ký, Admin xem
registration và thu hồi phiên khi đăng xuất. Giữ nguyên chốt SMTP của
runner. Phần CLI được kiểm tra riêng ở bước 4 với thao tác nhập mật khẩu
trực tiếp. Kết quả 536/536 trước đó thuộc MySQL test hiện tại.

### 6. Cleanup và điều kiện dừng

Runner tự dọn fixture theo scope của test. Kiểm tra lại 0 dòng trên
10 bảng test. Các dòng smoke ở schema ứng dụng được xử lý cùng datadir
diễn tập dùng một lần. Xuất số liệu sạch và đóng launcher trước khi
dừng server. Chỉ thực hiện bước xóa cây thư mục nếu được duyệt riêng và
đã kiểm tra tệp cần lưu.

```powershell
Set-Location -LiteralPath (Split-Path -Parent $lab)
Assert-LabServer $admin
Assert-LabListener
& $mysqladmin @admin shutdown
if ($LASTEXITCODE) { throw 'Shutdown chưa thành công. Giữ nguyên thư mục.' }
if (-not $server.WaitForExit(30000) -or @(Get-LabListener $port).Count) {
    throw 'Chưa xác nhận được server diễn tập đã dừng.'
}
$target = (Resolve-Path -LiteralPath $lab).Path
if ($target -ne [IO.Path]::GetFullPath('D:/Desktop/Nhom_13/mysql-clean-1k3a') -or
    ((Get-Item -LiteralPath $target -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    (Get-ChildItem -LiteralPath $target -Force -Recurse -Attributes ReparsePoint)) {
    throw 'Đích dọn không đúng thư mục diễn tập.'
}
# Sau phê duyệt cleanup và khi đã lưu minh chứng sạch ra ngoài $target:
Remove-Item -LiteralPath $target -Recurse -Force
```

Rủi ro cần chặn gồm nhầm cổng hay PID, đọc cấu hình có sẵn, DDL thành
công một phần, log chứa mật khẩu tạm, và xóa nhầm thư mục. Các bước
trên khóa đích bằng listener, PID, UUID và datadir, dùng clone với cấu
hình mới, dừng giữa các script khi có lỗi, và xác nhận đường dẫn trước
cleanup. Quy trình này đã được áp dụng cho instance 3307 sau khi
người vận hành phê duyệt và nhập mật khẩu tại máy.

## Tái lập và bàn giao

Làm theo [README](../README.md) và [hướng dẫn test MySQL](mysql-integration.md).
Không cần sao chép cấu hình máy phát triển. Để xác minh Python 3.11,
cần phê duyệt cài bản Python có Tcl/Tk theo người dùng, chọn rõ
`py -3.11` và tạo venv riêng. Giữ nguyên interpreter của dự án hiện
tại. Xem [hướng dẫn Python trên Windows](https://docs.python.org/3.14/using/windows.html).

## Kết quả cuối và minh chứng

Trên clone có tài liệu cập nhật, Python 3.14.5 với venv mới chạy nhóm
Unit 196/196 trong 6,40 giây và GUI component 150/150 trong 11,30 giây.
Cả hai có 0 Failed, 0 Errors, 0 Skipped, exit code 0. Clone được kiểm
tra độc lập với MySQL phát triển. Lượt chạy dưới đây dùng database
test đã được cấp phép ở workspace hiện tại:

| Nhóm | Passed |
|---|---:|
| Unit | 196 |
| Integration MySQL | 90 |
| GUI component | 150 |
| GUI flow mock | 56 |
| GUI flow MySQL | 44 |
| Tổng | 536 |

Integration riêng 90/90 trong 61,82 giây tính cả preflight. Hồi quy
536/536 trong 164,27 giây. Cả hai có 0 Failed, 0 Errors, 0 Skipped,
exit code 0 và không ghi nhận cảnh báo Tcl/Tkinter. Kiểm tra AST theo
cú pháp Python 3.11 trên 117 tệp, import trên 3.14.5 và
`git diff --check` đều đạt.

Audit cuối đọc 10 PK, 10 FK, 9 UNIQUE, 20 CHECK và đủ 11 index có
tên trong SQL trên database test. Đúng quyền DML và 0 dòng ở mỗi
bảng. Fingerprint chín bảng cũ khớp mốc, database chính vẫn có 9
bảng qua truy vấn chỉ đọc. Hai tệp cấu hình hiện hữu giữ nguyên
SHA-256. Hai runner giữ chốt SMTP và không gửi thư thật.

Git chỉ có ba thay đổi tài liệu gồm README, hướng dẫn MySQL test và
báo cáo này. Index trống. Kiểm tra danh mục tệp theo dõi và mẫu bí mật
trong lịch sử cục bộ không phát hiện cấu hình riêng, cache, venv, dump,
log hoặc khóa bí mật theo các dấu hiệu đã rà soát.

Minh chứng lưu ngoài repository tại `D:/Desktop/Nhom_13/phase-1k3a-evidence`.

- [Cài mới không dùng cache](D:/Desktop/Nhom_13/phase-1k3a-evidence/pip-replay-no-cache.log)
- [Smoke launcher và CLI](D:/Desktop/Nhom_13/phase-1k3a-evidence/clean-launcher.log), [run.bat](D:/Desktop/Nhom_13/phase-1k3a-evidence/clean-run-bat.log)
- [Unit trên clone](D:/Desktop/Nhom_13/phase-1k3a-evidence/clean-unit.log), [GUI component trên clone](D:/Desktop/Nhom_13/phase-1k3a-evidence/clean-gui-component.log)
- [Baseline](D:/Desktop/Nhom_13/phase-1k3a-evidence/baseline-536.log), [integration cuối](D:/Desktop/Nhom_13/phase-1k3a-evidence/integration-final.log), [hồi quy cuối](D:/Desktop/Nhom_13/phase-1k3a-evidence/regression-final.log)

## Kết quả trên MySQL cô lập và đề xuất nghiệm thu

Trên MySQL 26.7.0 tại `127.0.0.1:3307`, 001 chạy từ môi trường
rỗng và tạo 9 bảng. 002 tạo bảng `accounts`. Cả hai schema có
10 bảng InnoDB, 10 PK, 10 FK, 9 UNIQUE, 20 CHECK và 11 index khai
báo tên. Định nghĩa bảng của hai schema giống nhau. Quyền của hai
tài khoản giới hạn được đối chiếu theo từng bảng.
`check_database.py` thoát 0. Bootstrap CLI tạo đúng một Admin và
lần hai bị từ chối với mã 1.
[Minh chứng migration và Bootstrap CLI](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-20261130-004046/summary.txt).

Trong lượt tiếp tục, launcher kết nối MySQL thành công, mở màn
hình đăng nhập và tạo ảnh PNG. Lượt thu ảnh tiếp theo thoát 1
trong 2,40 giây vì lớp `EvidenceCases` chưa được gán `database`,
nên `AccountFixture.setUpClass` chủ động bỏ qua cả lớp. Log lượt
ghi ảnh ghi 0 test và 1 skip. Trình nghiệm thu tạm đã được sửa để
khởi tạo và kiểm tra `TestDatabaseClient` cho đúng cổng 3307, theo
cách runner chính cấp fixture. Bản sửa thu ảnh chưa chạy lại với
MySQL. Mã sản phẩm và runner chính giữ nguyên.
[Ảnh launcher](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-20261130-005422/00-launcher.png),
[log thu ảnh](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-20261130-005422/launcher-e2e.log).

| Kiểm thử trên 3307 | Passed | Failed | Errors | Skipped |
|---|---:|---:|---:|---:|
| Unit | 196 | 0 | 0 | 0 |
| Integration MySQL | 90 | 0 | 0 | 0 |
| GUI component | 150 | 0 | 0 | 0 |
| GUI flow mock | 56 | 0 | 0 | 0 |
| GUI flow MySQL | 44 | 0 | 0 | 0 |
| Hồi quy | 536 | 0 | 0 | 0 |

Integration riêng thoát 0 trong 59,04 giây. Hồi quy thoát 0
trong 161,90 giây theo trình nghiệm thu. Runner đo nội bộ 161,73
giây. Log hồi quy xác nhận cả ba ca E2E đều `ok`: Admin
đăng nhập vào Dashboard và đăng xuất, User đăng ký tài khoản và
đăng nhập, User đăng ký sự kiện và Admin đối chiếu kết quả.
Không thấy cảnh báo Tcl/Tkinter trong hai log. Hai runner giữ
chốt SMTP. Mã thoát 1 của trình nghiệm thu thuộc bước thu ảnh.
[Integration](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-20261130-005422/integration.log),
[hồi quy](D:/Desktop/Nhom_13/phase-1k3a-evidence/mysql-3307-20261130-005422/regression.log).

Cleanup xác nhận 0 dòng trên cả 10 bảng của mỗi schema cô lập.
MySQL 3307 đã dừng, data directory được giữ lại. Kiểm tra lại
sau khi máy nghỉ xác nhận 3307 vẫn trống. Service MySQL 3306
có PID mới và giữ UUID. Schema chính vẫn có 9 bảng, schema test
có 10 bảng và 0 dòng, SHA-256 của hai tệp cấu hình chính khớp.
SHA-256 của các minh chứng trong cả hai lượt cũng khớp manifest.

Đề xuất nghiệm thu cài đặt sạch trên Windows, Python 3.14.5 và
MySQL 26.7.0 dựa trên hai runner và log E2E. Ảnh Dashboard Admin,
User Portal và đăng ký sự kiện chưa được thu. Giữ nguyên kết quả
536 test và không khởi động lại 3307 chỉ để bổ sung ảnh. Runtime
Python 3.11, máy khác, DPI cao và nhiều màn hình chưa được kiểm chứng.
Migration database chính cần phê duyệt riêng.

## Triển khai database chính

Người vận hành chấp thuận nghiệm thu và chạy riêng 002 trên
`event_management` cổng 3306. Đã đối chiếu báo cáo và SHA-256 của
bản sao lưu, dung lượng 13.926 byte. Trình migration xác nhận
định nghĩa, số dòng và checksum của cả chín bảng cũ giữ nguyên.
`accounts` khớp định nghĩa đã nghiệm thu. Quyền của chín bảng cũ
được giữ theo từng bảng. Tài khoản ứng dụng chỉ có SELECT,
INSERT và UPDATE trên `accounts`. Kiểm tra độc lập bằng
`check_database.py` đạt với đúng danh sách 10 bảng.

Đã đối chiếu độc lập chín lệnh `SHOW CREATE TABLE` với bản sao
lưu và quyền theo bảng của `event_app`. Người vận hành đã
Bootstrap Admin chính thức thành công bằng CLI.

Dữ liệu trình diễn tiếng Việt được thêm trong một transaction
qua các service hiện có. Bộ dữ liệu gồm 2 địa điểm, 5 sự kiện,
4 người tham dự, 1 tài khoản User, 5 lượt đăng ký, 3 danh mục
và 3 khoản chi, 2 nhà tài trợ và 2 khoản tài trợ. Hai dòng lịch
sử email được ghi bằng bộ gửi giả lập và mang nhãn mô phỏng.
Đã xác minh đăng nhập User, đăng ký, hủy, đăng ký lại, check-in
lịch sử, số liệu sự kiện và tổng chi phí, tài trợ. Đã mở launcher
trên schema chính và thu ảnh đăng nhập cùng hai màn hình User
có dữ liệu. Mã trình diễn, bản sao lưu và ảnh nằm ngoài bản nộp
mã nguồn hoặc trong thư mục bị Git bỏ qua.

Bản chỉnh trải nghiệm Bootstrap có 27/27 test trực tiếp đạt
và gồm ba test mới cho CLI. Kết quả 536/536 ở phần trên là mốc
hồi quy đầy đủ đã chạy trong MySQL cô lập.
