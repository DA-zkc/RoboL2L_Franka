"""File resolution for the installed MuJoCo 3.x XML/include conventions.

The main document directory is tried first, then the including document. Asset
files use the effective global compiler directories after include expansion.
Only explicitly declared roots (or an exact read callback) are trusted.
"""
import copy
from pathlib import Path
import xml.etree.ElementTree as ET
from task_proposer.contracts import require

FILE_ATTRIBUTES=('file','fileleft','fileright','fileup','filedown','filefront','fileback')
DIRECTORY_ATTRIBUTES=('meshdir','texturedir','assetdir')


class NativeFileDependencies:
    def __init__(self,root,source_base,source_roots,*,include_assets=True,read_file=None):
        self.root=root;self.main=None if source_base is None else Path(source_base).resolve(strict=True)
        self.roots=[Path(p).resolve(strict=True) for p in source_roots]
        require(read_file is not None or self.roots and all(p.is_dir() and p!=Path('/') for p in self.roots),'declared source roots required')
        self.read_file=read_file;self.documents={};self.includes={};self.assets={};self.raw={};self.origins={};self.settings={};active=set()
        def collect(element,parent):
            self.origins[element]=parent
            if element.tag=='compiler':
                if 'assetdir' in element.attrib:
                    self.settings.update(meshdir=element.get('assetdir'),texturedir=element.get('assetdir'))
                self.settings.update(element.attrib)
            if element.tag=='include':
                require(element.get('file') and len(element)==0,'native include needs one source file and no children')
                path=self._resolve(element.get('file'),parent,kind='include')
                require(path not in active,'cyclic native XML dependency');active.add(path)
                require(path not in self.documents,'native XML file already included: '+str(path))
                raw=self.read(path);tree=ET.fromstring(raw);self.includes[element]=path;self.documents[path]=tree
                collect(tree,path.parent);active.remove(path)
            else:
                for child in element:collect(child,parent)
        collect(root,self.main)
        if include_assets:
            for tree in [root,*self.documents.values()]:
                for element in tree.iter():
                    if element.tag in ('include','compiler'):continue
                    for attribute in FILE_ATTRIBUTES:
                        if element.get(attribute):
                            path=self._resolve(element.get(attribute),self.origins[element],kind=element.tag)
                            self.read(path);self.assets[(element,attribute)]=path

    def read(self,path):
        path=Path(path).resolve(strict=True)
        require(self.read_file is not None or any(path.is_relative_to(root) for root in self.roots),'native dependency outside declared source roots: '+str(path))
        raw=self.read_file(path) if self.read_file is not None else path.read_bytes()
        self.raw[path]=raw;return raw

    def _resolve(self,name,parent,*,kind):
        path=Path(name)
        if kind!='include' and self.settings.get('strippath','false')=='true':path=Path(path.name)
        if path.is_absolute():return path.resolve(strict=True)
        if kind=='include':
            require(self.main is not None,'unresolved relative native dependency')
            base=self.main
        else:
            key='meshdir' if kind in ('mesh','hfield') else 'texturedir'
            directory=Path(self.settings.get(key) or self.settings.get('assetdir',''))
            require(directory.is_absolute() or self.main is not None,'unresolved relative native dependency')
            base=directory if directory.is_absolute() else self.main/directory
        primary=base/path
        if primary.is_file():return primary.resolve(strict=True)
        if parent is not None:
            fallback=parent/path
            if fallback.is_file():return fallback.resolve(strict=True)
        return primary.resolve(strict=True)

    def expanded_root(self):
        def append(parent,element):
            if element.tag=='include':
                for included in self.documents[self.includes[element]]:append(parent,included)
            else:parent.append(clone(element))
        def clone(element):
            copied=ET.Element(element.tag,dict(element.attrib));copied.text=element.text;copied.tail=element.tail
            for child in element:append(copied,child)
            return copied
        return clone(self.root)
