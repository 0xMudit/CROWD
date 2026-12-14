import {api} from './api'

type Ethereum = {
  isMetaMask?:boolean
  providers?: Ethereum[]
  request:(params:{method:string;params?:string[]})=>Promise<unknown>
}
type Solana = {
  connect:()=>Promise<{publicKey:{toString:()=>string}}>
  signMessage:(data:Uint8Array,format:string)=>Promise<{signature:Uint8Array}>
}
export async function signIn(network:'Ethereum'|'Solana'){
  const browser=window as Window & {ethereum?:Ethereum;phantom?:{solana?:Solana};solana?:Solana}
  const encode=new TextEncoder()
  if(network==='Ethereum'){
    const provider=browser.ethereum?.providers?.find(x=>x.isMetaMask)??browser.ethereum
    if(!provider) throw Error('Open CROWD in MetaMask’s browser or install an Ethereum wallet extension.')
    const accounts=await provider.request({method:'eth_requestAccounts'}) as string[]
    const address=accounts[0]
    const chain=Number(await provider.request({method:'eth_chainId'}))
    const {message}=await api.challenge(network,address,chain)
    const hex=Array.from(encode.encode(message),b=>b.toString(16).padStart(2,'0')).join('')
    const signature=await provider.request({method:'personal_sign',params:['0x'+hex,address]})
    return api.prove(String(signature))
  }
  const provider=browser.phantom?.solana??browser.solana
  if(!provider) throw Error('Open CROWD in Phantom’s browser or install a Solana wallet extension.')
  const address=(await provider.connect()).publicKey.toString()
  const {message}=await api.challenge(network,address,1)
  const {signature}=await provider.signMessage(encode.encode(message),'utf8')
  return api.prove(btoa(String.fromCharCode(...signature)))
}
