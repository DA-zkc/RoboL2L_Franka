"""Vertical candidate using the explicitly adjacent, hash-recorded contract helper."""
import importlib.util
from pathlib import Path


def main():
    shared=Path(__file__).resolve().with_name('audit_lift_oracle.py')
    spec=importlib.util.spec_from_file_location('private_lift_oracle_contract',shared)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.main(vertical=True,helper_path=Path(__file__).resolve())


if __name__=='__main__':main()
