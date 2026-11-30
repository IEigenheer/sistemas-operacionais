import pytest
from os_sim.filesystem import FileSystem, FileSystemError
from os_sim.domain import PCB


def pcb(pid): return PCB(pid,1,0,0)


@pytest.mark.parametrize('journal',[False,True])
def test_hierarchy_local_global_tables_and_permissions(journal):
    fs=FileSystem(4,8,2,journal); p,q=pcb('P'),pcb('Q')
    fs.create('/d','directory','rw',1); fs.create('/d/a','file','rw',2)
    assert fs.list('/d')==['a']
    assert fs.open(p,'/d/a','rw','f')==3
    assert fs.open(q,'/d/a','r','f')==3
    assert p.open_files[3]!=q.open_files[3] and len(fs.open_table)==2
    assert fs.write(p,'f','abcdefghij',3)==10
    f=fs.resolve('/d/a'); assert f.size==10 and f.modified==3 and len(fs.disk)==3
    assert fs.disk[f.first_block].next_block is not None
    assert fs.read(q,'f',3)==b'abc' and fs.read(q,'f')==b'defghij'
    with pytest.raises(FileSystemError): fs.write(q,'f','x',4)
    with pytest.raises(FileSystemError): fs.remove('/d/a',4)
    fs.close(p,'f'); fs.close(q,'f')
    with pytest.raises(FileSystemError): fs.read(q,'f')
    fs.create('/d/ro','file','r',4)
    with pytest.raises(FileSystemError): fs.open(p,'/d/ro','w','x')
    with pytest.raises(FileSystemError): fs.remove('/d',5)
    fs.remove('/d/a',5); assert len(fs.disk)==0
    fs.remove('/d/ro',5); fs.remove('/d',5); assert fs.list('/')==[] and not fs.open_table


def test_cache_lru_and_write_through():
    fs=FileSystem(4,4,2); p=pcb('P')
    fs.create('/a','file','rw',0); fs.open(p,'/a','rw','a'); fs.write(p,'a','abcdefgh',1); fs.close(p,'a')
    for i in range(2):
        fs.open(p,'/a','r','a'); assert fs.read(p,'a')==b'abcdefgh'; fs.close(p,'a')
    assert (fs.cache.hits,fs.cache.misses)==(2,2)
    fs.open(p,'/a','w','a'); fs.write(p,'a','ZZ',2); fs.close(p,'a')
    fs.open(p,'/a','r','a'); assert fs.read(p,'a')==b'ZZcdefgh'; fs.close(p,'a')
    fs.remove('/a',3); assert not fs.cache.entries


def test_cache_capacity_eviction():
    fs=FileSystem(2,5,1); p=pcb('P')
    fs.create('/a','file','rw',0); fs.open(p,'/a','rw','a'); fs.write(p,'a','abcd',1); fs.close(p,'a')
    fs.open(p,'/a','r','a'); assert fs.read(p,'a')==b'abcd'; assert len(fs.cache.entries)==1
    assert list(fs.cache.entries)==[1]


def test_disk_full_atomic_and_journal_recovery():
    fs=FileSystem(4,1,1,True); p=pcb('P')
    fs.create('/a','file','rw',0); fs.open(p,'/a','rw','a'); fs.write(p,'a','abcd',1)
    before=fs._image(); count=len(fs.journal.records)
    with pytest.raises(FileSystemError): fs.write(p,'a','x',2)
    assert fs._image()==before and len(fs.journal.records)==count
    fs.close(p,'a'); fs.journal.prepare('uncommitted',fs.initial_image)
    fs.recover(); assert fs._image()==before
    fs.open(p,'/a','r','a'); assert fs.read(p,'a')==b'abcd'


def test_invalid_path_and_missing_entries():
    fs=FileSystem()
    with pytest.raises(FileSystemError): fs.create('relative','file','rw',0)
    with pytest.raises(FileSystemError): fs.remove('/missing',0)
    with pytest.raises(FileSystemError): fs.create('/../x','file','rw',0)
