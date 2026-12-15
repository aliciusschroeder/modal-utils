import sys


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        from .build import build_all, print_overview, print_results, whole_coll

        print("===== Building all images =====")

        print("Image collection overview:")
        print_overview(whole_coll)
        results = build_all(whole_coll)
        print_results(results)
        print("===== Build complete =====")
        return
    
    print("No valid command provided. Use 'build' to build all images.")


if __name__ == "__main__":
    main()
