# course_war_bs4.py

`course_war_bs4.py` adalah versi Python + BeautifulSoup untuk memantau kuota kelas SIX dan langsung mencoba mengambil kelas target ketika ada kursi kosong.

Alur utamanya:

```text
Cek kuota -> Batal Kirim -> Ambil -> Kirim
```

Script berhenti setelah target berhasil ditambahkan dan KRS berhasil dikirim.

## Kebutuhan

- Python 3.10 atau lebih baru
- Session SIX yang masih aktif di browser
- Cookie `khongguan` dan `nissin` dari domain `six.itb.ac.id`

Install dependency:

```powershell
cd E:\Documents\GitHub\sniper-handal
python -m pip install -r requirements.txt
```

Isi `requirements.txt`:

```text
beautifulsoup4
requests
```

## Cookie

Script membaca cookie dari environment variable:

- `SIX_KHONGGUAN`
- `SIX_NISSIN`

Cara mengambil cookie:

1. Buka SIX di browser dan pastikan sudah login.
2. Tekan `F12` untuk membuka Developer Tools.
3. Buka tab `Application`.
4. Di sidebar kiri, buka `Cookies`.
5. Pilih domain `https://six.itb.ac.id`.
6. Cari cookie bernama `khongguan` dan `nissin`.
7. Salin isi kolom `Value` masing-masing cookie.

Set cookie di PowerShell sebelum menjalankan script:

```powershell
$env:SIX_KHONGGUAN="isi_cookie_khongguan"
$env:SIX_NISSIN="isi_cookie_nissin"
python .\course_war_bs4.py
```

Cookie harus diambil dari sesi SIX yang sudah login. Perlakukan cookie seperti password: jangan commit, upload, atau bagikan nilainya.

## URL Yang Perlu Diubah

Ada beberapa bagian URL yang harus cocok dengan akun, semester, rencana studi, dan kelas target.

Contoh URL rencana studi:

```text
https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasi/rencanastudi/2021048539
```

Bagian yang perlu diperhatikan:

- `18223113`: NIM.
- `2026-1`: tahun akademik dan semester.
- `2021048539`: angka unik rencana studi atau ID data akademik di SIX.

Nilai tersebut dipakai di:

```python
PLAN_URL = "https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasi/rencanastudi/2021048539"
PLAN_FORM_ACTION_FRAGMENT = "/registrasi/rencanastudi/aD/2021048539"
```

Contoh URL kelas target:

```text
https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasI/mk/2021048539/kelas/50713?fakultas=FSRD&prodi=174#50713
```

Bagian yang perlu diubah:

- `18223113`: NIM.
- `2026-1`: tahun akademik dan semester.
- `2021048539`: angka unik yang sama dengan rencana studi.
- `50713`: ID kelas atau ID mata kuliah spesifik pada URL kelas.
- `fakultas=FSRD`: kode fakultas.
- `prodi=174`: kode prodi.
- `#50713`: anchor ID kelas, biasanya sama dengan ID kelas pada path.

Cara paling aman mendapat URL target adalah dari SIX langsung:

1. Buka halaman pengambilan rencana studi di SIX.
2. Cari mata kuliah yang ingin diambil.
3. Buka daftar kelasnya secara spesifik.
4. Pilih kelas yang diinginkan sampai URL browser berubah ke URL kelas.
5. Salin URL tersebut ke `TARGETS[].url`.

Jika satu halaman berisi beberapa kelas, gunakan `notice_index` untuk memilih elemen kelas:

- `notice_index=0`: kelas pertama.
- `notice_index=1`: kelas kedua.
- `notice_index=2`: kelas ketiga.

Untuk target saat ini, `notice_index=1` dipakai agar script memilih kelas kedua.

## Target Saat Ini

Target dikonfigurasi di bagian `TARGETS` pada `course_war_bs4.py`.

Konfigurasi saat ini mengambil:

```text
DK3014 / class 02
```

Hal penting:

- URL target mengarah ke halaman kelas DK3014.
- `notice_index=1` berarti script memilih elemen kelas kedua pada halaman SIX.
- Jika halaman hanya punya satu elemen kelas, script akan error daripada mengambil kelas yang salah.

Contoh struktur target:

```python
Target(
    course_code="DK3014",
    label="DK3014 / class 02",
    notice_index=1,
    url="https://six.itb.ac.id/app/.../kelas/50713?...#50713",
    add_success_pattern=re.compile(r"berhasil ditambahkan", re.I),
)
```

Gunakan `notice_index=0` untuk kelas pertama, `notice_index=1` untuk kelas kedua, dan seterusnya.

## Cara Menjalankan

```powershell
cd E:\Documents\GitHub\sniper-handal
$env:SIX_KHONGGUAN="isi_cookie_khongguan"
$env:SIX_NISSIN="isi_cookie_nissin"
python .\course_war_bs4.py
```

Output normal ketika semua target penuh:

```text
[12:03:45] All target classes are full. Retrying in 1.0s...
```

Ketika kursi ditemukan:

```text
[12:04:10] DK3014 / class 02 seat found (1 available). Starting registration...
[12:04:11] Batal Kirim confirmed (+900 ms).
[12:04:11] Ambil confirmed (+1200 ms).
[12:04:12] Kirim confirmed (+1800 ms).
```

## Perilaku Retry

Retry normal:

```python
RETRY_DELAY_SECONDS = 1.0
```

Jika SIX membalas `429 Too Many Requests`, script tidak berhenti. Script akan menunggu:

```python
TOO_MANY_REQUESTS_RETRY_SECONDS = 600.0
```

lalu lanjut polling lagi.

## Jika Kirim Gagal

Jika `Ambil` berhasil tetapi `Kirim` gagal, script akan mencoba menjaga KRS tetap rapi:

1. Reload halaman KRS.
2. Cari mata kuliah yang punya tulisan `Kuota penuh`.
3. Hapus mata kuliah tersebut.
4. Kirim ulang KRS.
5. Jika tidak ada marker `Kuota penuh`, script menghapus target yang baru saja diambil.

Jika safety re-submit juga gagal, cek KRS secara manual di browser.

## Troubleshooting

`Missing cookie environment variable`

Cookie belum diset. Set `SIX_KHONGGUAN` dan `SIX_NISSIN` di PowerShell sebelum menjalankan script.

`401`, `403`, atau redirect ke login

Cookie sudah tidak valid, salah akun, atau sesi SIX sudah logout. Ambil cookie baru dari browser yang masih login.

`429 Too Many Requests`

SIX sedang membatasi request. Script akan otomatis menunggu sesuai `TOO_MANY_REQUESTS_RETRY_SECONDS`, lalu mencoba lagi.

`Target class element #2 was not found`

Script dikunci ke kelas kedua dengan `notice_index=1`, tetapi response SIX tidak memuat dua elemen kelas. Cek URL target atau struktur halaman SIX.

`Could not read target capacity or its Ambil button`

HTML yang diterima tidak sesuai halaman kelas normal, cookie tidak valid, atau SIX mengubah struktur halaman.

## Catatan Operasional

- Jangan jalankan beberapa script agresif bersamaan untuk akun yang sama.
- Jangan menurunkan delay terlalu kecil jika sering terkena `429`.
- Setelah script berhasil, tetap cek KRS di SIX untuk memastikan hasil akhirnya sesuai.
