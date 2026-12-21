import subprocess
result = subprocess.run(
    ['curl', '-s', '-w', '\n%{http_code}', '-X', 'POST', 'https://globalmatchback.vercel.app/api/auth/login/',
     '-H', 'Content-Type: application/json',
     '-d', '{"email":"designpointjbd@gmail.com","password":"test"}'],
    capture_output=True, text=True, cwd=r'D:\5 Web Developmet\globalMatch\backend'
)
print('stdout:', result.stdout)
print('stderr:', result.stderr)
