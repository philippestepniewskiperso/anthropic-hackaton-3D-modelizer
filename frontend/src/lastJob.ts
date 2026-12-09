const KEY = 'modelizer.lastJob'

export const getLastJobId = () => sessionStorage.getItem(KEY)
export const setLastJobId = (id: string) => sessionStorage.setItem(KEY, id)
