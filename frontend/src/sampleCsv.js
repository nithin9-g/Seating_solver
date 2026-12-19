export const SAMPLE_FAMILIES_CSV = [
  'family_name,total_guests,elderly_count,wheelchair_count,is_vip,avoid_families',
  'Sharma Family,8,2,1,true,Verma Family',
  'Verma Family,7,2,0,false,',
  'Kapoor Family,9,1,0,true,Malhotra Family',
  'Malhotra Family,8,2,0,true,',
  'Patel Clan,12,2,0,true,',
  'Gupta Family,7,1,1,false,Singhal Family',
  'Singhal Family,6,1,0,false,',
  'Mehta Family,8,0,0,true,',
  'Bhatia Family,7,1,0,true,',
  'Iyer Family,8,5,0,false,',
  'Nair Family,6,4,1,false,',
  'Joshi Family,7,4,0,false,',
  'Rao Family,6,1,2,false,',
  'Menon Family,5,3,3,false,',
  'Reddy Family,7,1,1,true,Naidu Family',
  'Naidu Family,6,1,0,false,',
  'Chopra Family,7,2,0,false,',
  'Arora Family,6,0,0,false,',
  'Jain Family,5,1,0,false,',
  'Bhatnagar Family,6,0,0,false,',
].join('\n')

export function downloadSampleCsv() {
  const blob = new Blob([SAMPLE_FAMILIES_CSV], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', 'shaadi_families_sample.csv')
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
